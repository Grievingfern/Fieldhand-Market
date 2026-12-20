"""Every test uses local data and isolated orders. No real inputs are sent."""
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from threading import Event
from unittest.mock import patch

from market import (Rules, price, choose, Book, Pick, Practice, Ledger, Trader, Stop,
                    demo_books)
from vision import Frame, Unreadable, numeric, item


class DecisionTests(unittest.TestCase):
    def setUp(self):
        self.r=Rules()
        self.books=demo_books()

    def test_demo_ranking(self):
        quotes=[price(b,self.r) for b in self.books]
        winners=choose(quotes,self.r.budget,self.r.slots)
        self.assertEqual([p.name for p in winners],['Flax','Mythril Ore','Walnut Log'])
        self.assertEqual(sum(p.cost for p in winners),77028)
        self.assertEqual(sum(p.profit for p in winners),28237)

    def test_best_combination_beats_highest_single(self):
        offers=[Pick(self.books[n],cost,10,profit,'') for n,(cost,profit) in
                enumerate([(70000,18000),(50000,13000),(50000,12000)])]
        self.assertEqual(choose(offers,100000,2),offers[1:])
        self.assertEqual(choose(offers,100000,1),offers[:1])
        self.assertEqual(choose(offers,49999,2),[])

    def test_duplicate_name(self):
        p=price(self.books[0],self.r)
        self.assertEqual(choose([p,p],100000,5),[p])

    def test_fees_and_resale(self):
        q=price(self.books[0],self.r)
        self.assertEqual((q.cost,q.ask,q.profit),(25200,916,9608))
        self.assertLess(q.ask,q.book.competitor)
        self.assertEqual(price(self.books[0],Rules(sell_fee=0,buy_fee=0)).cost,24000)

    def test_round_against_profit(self):
        q=price(replace(self.books[0],unit=731,qty=1),Rules(minimum=1))
        self.assertEqual(q.cost,768)
        self.assertEqual(q.profit,916*95//100-768)

    def test_demand_and_volatility(self):
        self.assertEqual(price(self.books[5],self.r).reason,'Volatile sales')
        self.assertEqual(price(self.books[6],self.r).reason,'Thin demand')
        self.assertEqual(price(self.books[4],self.r).reason,'Low net gil')

    def test_budget_includes_fees(self):
        self.assertEqual(price(self.books[0],self.r,25000).reason,'Over budget')
        self.assertEqual(price(self.books[-1],self.r).reason,'Stack limit')
        self.assertEqual(price(self.books[0],self.r,25200).reason,'')

    def test_one_outlier_does_not_raise_ask(self):
        b=replace(self.books[0],prices=(800,800,800,800,99999999))
        self.assertLess(price(b,self.r).ask,800)

    def test_no_gap_and_low_roi(self):
        self.assertEqual(price(replace(self.books[0],competitor=600),self.r).reason,'No price gap')
        self.assertEqual(price(self.books[0],Rules(roi=50)).reason,'Low return')

    def test_invalid_data(self):
        for change in ({'unit':-1},{'qty':0},{'qty':10000},{'volumes':(5,)*4},
                       {'prices':(0,)*5},{'unit':1.25},{'row':10}):
            with self.subTest(change=change),self.assertRaises(Stop):
                replace(self.books[0],**change)

    def test_bad_limits(self):
        for kwargs in ({'budget':100001},{'budget':0},{'budget':True},{'minimum':-1},
                       {'passes':0},{'buy_fee':77},{'slots':0},{'rows':11},{'interval':1}):
            with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):
                Rules(**kwargs)


class OrderTests(unittest.TestCase):
    def setUp(self):
        self.r=Rules(passes=1)
        self.ledger=Ledger(':memory:')
        self.addCleanup(self.ledger.close)
        self.stop=Event()
        self.io=Practice(self.stop,pace=0)
        self.events=[]

    def runbot(self,scan=False):
        t=Trader(self.io,self.r,self.ledger,lambda *e:self.events.append(e),scan)
        t.run()
        return t

    def test_practice_does_not_book_fake_income(self):
        self.runbot()
        self.assertEqual(len(self.io.listed),3)
        self.assertEqual(self.ledger.spent(),77028)
        self.assertEqual(self.io.paid,77028)
        self.assertTrue(all(r['payout'] is None and r['status']=='LISTED' for r in self.ledger.all()))

    def test_scan_no_orders(self):
        self.runbot(True)
        self.assertEqual(self.ledger.all(),[])
        self.assertEqual(self.io.paid,0)

    def test_changed_listing(self):
        self.io.checkout=lambda pick:None
        self.runbot()
        self.assertEqual(self.ledger.all(),[])

    def test_unexpected_total_no_reservation(self):
        self.io.checkout=lambda pick:pick.cost+1
        with self.assertRaises(Stop):
            self.runbot()
        self.assertEqual(self.ledger.all(),[])
        self.assertEqual(self.io.paid,0)

    def test_stop_during_purchase(self):
        def fail(*a):
            raise Stop('focus lost')
        self.io.buy=fail
        with self.assertRaises(Stop):
            self.runbot()
        self.assertEqual(self.ledger.all()[0]['status'],'RESERVED')
        with self.assertRaises(Stop):
            self.runbot()

    def test_failed_post_halts_and_blocks_new_trade(self):
        def fail(*a):
            raise Stop('post uncertain')
        self.io.post=fail
        with self.assertRaises(Stop):
            self.runbot()
        self.assertEqual(self.ledger.all()[0]['status'],'POSTING')
        self.assertEqual(len(self.ledger.all()),1)
        with self.assertRaises(Stop):
            self.runbot()

    def test_mapping_failure_after_purchase(self):
        with patch.object(self.io,'prepare_sale',side_effect=Stop('wrong inventory')):
            with self.assertRaises(Stop):
                self.runbot()
        self.assertEqual(self.ledger.all()[0]['status'],'BOUGHT')
        self.assertGreater(self.io.paid,0)

    def test_persistence_after_restart(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'orders.db'
            db=Ledger(path)
            db.start(self.r)
            p=price(demo_books()[0],self.r)
            order=db.reserve(p,p.cost)
            db.close()
            again=Ledger(path)
            try:
                with self.assertRaises(Stop):
                    again.start(self.r)
                again.change(order,'RESERVED','VOID')
                again.start(self.r)
                self.assertFalse(again.held())
            finally:
                again.close()

    def test_realized_no_recycling(self):
        self.runbot()
        r=self.ledger.all()[0]
        self.ledger.change(r['id'],'LISTED','SOLD',r['cost']+550)
        self.assertEqual(self.ledger.spent(),77028)
        self.assertEqual(self.ledger.all()[0]['payout']-r['cost'],550)
        self.assertIn(r['item'].casefold(),self.ledger.held())
        self.ledger.start(self.r)
        self.assertNotIn(r['item'].casefold(),self.ledger.held())

    def test_second_sweep_does_not_reset_cap(self):
        self.r=Rules(passes=4,slots=10)
        self.runbot()
        self.assertLessEqual(self.io.paid,self.r.budget)
        self.assertEqual(len({p.name for p in self.io.listed}),len(self.io.listed))

    def test_ledger_second_line_of_defense(self):
        l=self.ledger
        l.start(Rules(budget=27000))
        p=price(demo_books()[0],self.r)
        order=l.reserve(p,p.cost)
        l.change(order,'RESERVED','LISTED')
        with self.assertRaises(Stop):
            other=price(demo_books()[1],self.r)
            l.reserve(other,other.cost)

    def test_cancelled_session(self):
        self.stop.set()
        with self.assertRaises(Stop):
            self.runbot()
        self.assertEqual(self.io.paid,0)

    def test_invalid_transition(self):
        self.runbot()
        with self.assertRaises(Stop):
            self.ledger.change(1,'LISTED','VOID')
        with self.assertRaises(Stop):
            self.ledger.change(1,'LISTED','SOLD',-1)


class ReadingTests(unittest.TestCase):
    def test_amounts(self):
        for bad in ('9.200','1 000','200g','-20','1,00','l,000','1O','1,000,000,000',''):
            with self.assertRaises(Unreadable):
                numeric(bad)
        self.assertEqual(numeric('100,000'),100000)
        self.assertEqual(numeric('0'),0)

    def test_name(self):
        self.assertEqual(item('  Ash   Log '),'Ash Log')
        with self.assertRaises(Unreadable):
            item('000,000')

    def test_capture(self):
        img=Frame(64,64,bytes(range(256))*16)
        ref=img.template([10,10,18,10])
        self.assertTrue(img.matches(ref))
        self.assertFalse(Frame(64,64,bytes(4096)).matches(ref))
        with self.assertRaises(Stop):
            img.crop([60,0,10,10])
        with self.assertRaises(Unreadable):
            Frame(40,15,bytes(600)).text_image()
