"""Market decisions, spending reservations and the common trading loop."""
from __future__ import annotations

from dataclasses import dataclass
import itertools
import sqlite3
import statistics
import time
import uuid

MAX_GIL = 999_999_999
RUN_CAP = 100_000


class Stop(Exception):
    """An uncertain trade must never be retried automatically."""


@dataclass(frozen=True)
class Rules:
    budget: int = RUN_CAP
    per_stack: int = 40000
    minimum: int = 1000
    roi: int = 15
    buy_fee: int = 5
    sell_fee: int = 5
    slots: int = 3
    passes: int = 3
    interval: int = 60
    rows: int = 3

    def __post_init__(self):
        for key, lo, hi in [('budget',1,RUN_CAP),('per_stack',1,RUN_CAP),
                 ('minimum',1,RUN_CAP),('roi',0,1000),('buy_fee',0,20),('sell_fee',0,20),
                 ('slots',1,10),('passes',1,60),('interval',15,1800),('rows',1,10)]:
            v = getattr(self,key)
            if type(v) is not int or not lo <= v <= hi:
                raise ValueError(f"Set {key.replace('_',' ')} between {lo} and {hi}.")


@dataclass(frozen=True)
class Book:
    name: str
    unit: int
    qty: int
    competitor: int
    prices: tuple
    volumes: tuple
    row: int

    def __post_init__(self):
        if not self.name.strip() or len(self.name)>80 or not self.name.isprintable():
            raise Stop('Unreadable item name.')
        if len(self.prices)!=5 or len(self.volumes)!=5 or not 0<=self.row<10:
            raise Stop('Need five matching sale records and one visible offer.')
        for n in (self.unit, self.competitor, *self.prices):
            if type(n) is not int or not 1<=n<=MAX_GIL:
                raise Stop('Invalid unit price.')
        for n in (self.qty, *self.volumes):
            if type(n) is not int or not 1<=n<=9999:
                raise Stop('Invalid stack quantity.')


@dataclass(frozen=True)
class Pick:
    book: Book
    cost: int
    ask: int
    profit: int
    reason: str

    @property
    def name(self):
        return self.book.name


def price(book, rules, remaining=None, held=()):
    """Quote a whole stack. Round fees against us on both sides."""
    if remaining is None:
        remaining = rules.budget
    gross = book.unit * book.qty
    cost = gross + (gross * rules.buy_fee + 99)//100
    typical = statistics.median(book.prices)
    # Don't base valuation on a single overpriced listing or sale.
    ask = max(0, min(book.competitor - 1, typical*97//100, sorted(book.prices)[1]))
    net = ask * book.qty * (100-rules.sell_fee)//100
    profit = net - cost
    reason = ''
    if book.name.casefold() in held:
        reason = 'Already held'
    elif book.competitor <= book.unit:
        reason = 'No price gap'
    elif cost > min(remaining, rules.budget):
        reason = 'Over budget'
    elif cost > rules.per_stack:
        reason = 'Stack limit'
    elif book.qty > sum(book.volumes)//2 or book.qty > 2*statistics.median(book.volumes):
        reason = 'Thin demand'
    elif sorted(book.prices)[3]*100 > 140*sorted(book.prices)[1]:
        reason = 'Volatile sales'
    elif profit < rules.minimum:
        reason = 'Low net gil'
    elif 100*profit < rules.roi*cost:
        reason = 'Low return'
    elif ask*book.qty > MAX_GIL:
        reason = 'Listing too large'
    return Pick(book,cost,ask,profit,reason)


def choose(quotes, remaining, slots):
    """Exact subset search for the best projected net within the two limits."""
    good = [q for q in quotes if not q.reason]
    if len(good)>10:
        raise Stop('At most 10 visible rows per sweep.')
    best, score = (), (0,0)
    for count in range(1,min(len(good),slots)+1):
        for group in itertools.combinations(good,count):
            if len({q.name.casefold() for q in group})!=count:
                continue
            spent = sum(q.cost for q in group)
            value = (sum(q.profit for q in group),-spent)
            if spent <= remaining and value>score:
                score,best = value, group
    return sorted(best,key=lambda q:-q.profit)


SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY, started INTEGER, cap INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS lots (
    id INTEGER PRIMARY KEY, run TEXT, stamp INTEGER, item TEXT, qty INTEGER,
    cost INTEGER, ask INTEGER, projected INTEGER, status TEXT, payout INTEGER,
    UNIQUE (run,item));
"""


class Ledger:
    """SQLite persists the full cost before the final purchase click."""
    def __init__(self,path):
        self.db = sqlite3.connect(path, timeout=3)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.db.execute('PRAGMA synchronous=FULL')
        self.run = None

    def start(self, rules):
        if self.uncertain():
            raise Stop("An interrupted order needs review. Open Orders before trading.")
        self.run=uuid.uuid4().hex
        with self.db:
            self.db.execute("INSERT INTO runs VALUES(?,?,?)",(self.run,int(time.time()),rules.budget))

    def spent(self):
        return self.db.execute("SELECT COALESCE(SUM(cost),0) FROM lots WHERE run=?",
                               (self.run,)).fetchone()[0]

    def held(self):
        return {r[0].casefold() for r in self.db.execute(
            "SELECT item FROM lots WHERE status IN ('RESERVED','BOUGHT','POSTING','LISTED') OR run=?",
            (self.run,))}

    def uncertain(self):
        return self.db.execute("SELECT COUNT(*) FROM lots WHERE status IN ('RESERVED','BOUGHT','POSTING')").fetchone()[0]

    def reserve(self,pick,charge):
        if pick.reason or type(charge) is not int or not 0<charge<=pick.cost:
            raise Stop("Unverified purchase amount.")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            cap=self.db.execute("SELECT cap FROM runs WHERE id=?",(self.run,)).fetchone()
            if (not cap or self.uncertain() or pick.name.casefold() in self.held()
                    or self.spent()+charge>min(cap[0],RUN_CAP)):
                raise Stop("Budget or existing order prevents this purchase.")
            return self.db.execute("INSERT INTO lots(run,stamp,item,qty,cost,ask,projected,status) "
                "VALUES(?,?,?,?,?,?,?,'RESERVED')",(self.run,int(time.time()),pick.name,
                pick.book.qty,charge,pick.ask,pick.profit+pick.cost-charge)).lastrowid

    def change(self,lot,old,new,payout=None):
        routes={'RESERVED':('BOUGHT','VOID','LISTED','SOLD'),
                'BOUGHT':('POSTING','LISTED','SOLD'),
                'POSTING':('LISTED','SOLD'),'LISTED':('SOLD',)}
        if new not in routes.get(old,()):
            raise Stop("Invalid order update.")
        if new=='SOLD' and (type(payout) is not int or not 0<=payout<=MAX_GIL):
            raise Stop('Enter the actual net gil received for this whole stack.')
        with self.db:
            c=self.db.execute("UPDATE lots SET status=?,payout=? WHERE id=? AND status=?",(new,payout,lot,old))
            if c.rowcount!=1:
                raise Stop("Order already changed. Refresh Orders.")

    def all(self):
        return list(self.db.execute("SELECT * FROM lots ORDER BY id DESC"))

    def close(self):
        self.db.close()


class Trader:
    def __init__(self,adapter,rules,ledger,emit,scan_only=False):
        self.io,self.r,self.db,self.emit=adapter,rules,ledger,emit
        self.scan=scan_only
        self.count=0
        self.projected=0
        self.quotes=[]

    def note(self,msg):
        self.emit('log',msg)

    def run(self):
        if not self.scan:
            self.db.start(self.r)
        total=1 if self.scan else self.r.passes
        for lap in range(total):
            self.io.guard()
            self.note(f'Sweep {lap+1}/{total}   ·   Reading current offers and five sales per item')
            books=self.io.scan()
            remaining=self.r.budget-self.db.spent()
            held=self.db.held()
            self.quotes=[price(b,self.r,remaining,held) for b in books]
            group=choose(self.quotes,remaining,self.r.slots-self.count)
            self.emit('quotes',(self.quotes,group))
            if self.scan:
                self.note('Scan finished. No purchases or listings submitted.')
                return
            if not group:
                self.note("No profitable stack meets the limits on this pass.")
            for pick in group:
                self.io.guard()
                self.note(f"Rechecking {pick.name} × {pick.book.qty} before checkout.")
                charge=self.io.checkout(pick)
                if charge is None:
                    self.note(f"{pick.name} changed. Skipped before checkout.")
                    continue
                raw=pick.book.qty*pick.book.unit
                if charge not in (pick.cost,raw+raw*self.r.buy_fee//100):
                    raise Stop("Total does not match the configured fee. No purchase.")
                self.io.guard()
                lot=self.db.reserve(pick,charge)
                self.emit('stats',(self.db.spent(),self.projected,self.count))
                self.io.buy(pick,charge)
                self.db.change(lot,'RESERVED','BOUGHT')
                self.note(f'Bought {pick.name} for {charge:,} gil including fees.')
                self.io.prepare_sale(pick)
                self.io.guard()
                self.db.change(lot,'BOUGHT','POSTING')
                self.io.post(pick)
                self.db.change(lot,'POSTING','LISTED')
                self.count+=1
                self.projected+=pick.profit+pick.cost-charge
                self.emit('stats',(self.db.spent(),self.projected,self.count))
                self.note(f'Listed {pick.name} at {pick.ask:,} each. Awaiting a buyer.')
                self.io.home()
            if self.count>=self.r.slots or self.r.budget-self.db.spent()<=0:
                break
            if lap+1<total:
                self.note(f'Waiting {self.r.interval}s before the next sweep.')
                self.io.sleep(self.r.interval)
        self.note(f'Finished with {self.count} listing(s). Listed items are still unsold.')


def demo_books():
    # Invented prices, never used as live values.
    data=[
        ('Mythril Ore',600,40,950,(922,945,960,940,970),(50,50,30,60,40)),
        ('Walnut Log',240,99,356,(370,365,376,348,365),(99,70,90,99,87)),
        ('Flax',320,80,514,(500,505,520,515,488),(80,100,87,75,99)),
        ('Silver Ore',775,35,1060,(1065,1070,1040,1080,1075),(40,30,70,80,50)),
        ('Elm Log',200,50,208,(210,204,207,205,222),(60,80,90,60,70)),
        ('Electrum Ore',900,30,2050,(1900,2450,860,955,1030),(55,75,85,40,55)),
        ('Cotton Boll',105,99,355,(360,345,370,376,344),(4,10,8,4,9)),
        ('Oak Log',1000,80,1500,(1500,1450,1430,1500,1460),(99,99,80,60,70))]
    return [Book(*v,i) for i,v in enumerate(data)]


class Practice:
    """Small offline exchange. It accepts listings without inventing sale revenue."""
    def __init__(self,cancel,books=None,pace=0.35):
        self.cancel=cancel
        self.books=demo_books() if books is None else books
        self.pace=pace
        self.pending=None
        self.listed=[]
        self.paid=0
        self.state='HOME'

    def guard(self):
        if self.cancel.is_set():
            raise Stop('Stopped.')

    def sleep(self,s):
        if self.cancel.wait(min(s,self.pace)):
            raise Stop('Stopped.')

    def scan(self):
        self.sleep(1)
        return list(self.books)

    def checkout(self,pick):
        self.sleep(1)
        if pick.book not in self.books:
            return None
        self.state='CHECK'
        self.pending=pick
        return pick.cost

    def buy(self,pick,charge):
        self.guard()
        if self.pending!=pick or charge!=pick.cost or self.state!='CHECK':
            raise Stop('Purchase mismatch.')
        self.books.remove(pick.book)
        self.paid+=charge
        self.state='BOUGHT'

    def prepare_sale(self,pick):
        self.sleep(1)
        if self.pending!=pick or self.state!='BOUGHT':
            raise Stop('Inventory mismatch.')
        self.state='SELL'

    def post(self,pick):
        self.guard()
        if self.pending!=pick or self.state!='SELL':
            raise Stop('Sale mismatch.')
        self.listed.append(pick)
        self.state='LISTED'

    def home(self):
        self.pending=None
        self.state='HOME'
