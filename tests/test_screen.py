"""Simulate the screen sequence without connecting to any game."""
import unittest
import threading
from unittest.mock import patch
import ctypes as C

from market import Stop, Ledger, Rules, Trader
from screen import Screen, FIELDS, validate
from vision import center, offset, Unreadable
import desktop


class Panel:
    def __init__(self,pc):
        self.pc=pc
        self.h=800
        self.page=pc.page
        self.cells=pc.pages[self.page].copy()

    def crop(self,box):
        if tuple(box) not in self.cells:
            raise Unreadable('empty')
        return self.cells[tuple(box)]

    def matches(self,anchor):
        return anchor['ref'] in self.pc.labels[self.page]


class FakeOCR:
    @staticmethod
    def read(value,kind,variant=0):
        return value


class Client:
    """An isolated in-memory test market. It never touches Windows."""
    def __init__(self):
        self.m={'screen':[1100,800],'wait':.5}
        self.labels={
          'HOME':['home'],'OFFERS':['history','exit'],'HISTORY':['back'],
          'PROMPT':['yes'],'PAID':['goto'],'SELL':['list','blur'],
          'DONE':['receipt','return']}
        self.page='HOME'
        self.pages={p:{} for p in self.labels}
        self.actions=[]
        self.price=5
        self.quit=False
        self.charged=0
        self.orders=0
        for i,key in enumerate(FIELDS):
            self.m[key]={'box':[5+(i%6)*165,10+(i//6)*95,144,22]}
            if FIELDS[key][0]=='label':
                self.m[key]['ref']=key
        for first,second in [('watch','watch2'),('past','past2'),('postname','post2')]:
            self.m[second]['box']=offset(self.m[first]['box'],34)
        for name,ref in [('to_sale','goto'),('to_home','return')]:
            self.m[name]=[dict(box=[30,560,50,20],ref=ref,action='Left',point=[60,570],wait=1.0)]
        self.positions={k:center(self.m[k]['box']) for k in FIELDS}
        self.put('HOME','watch','Mythril Ore')
        self.put('OFFERS','title','Mythril Ore')
        self.put('OFFERS','unit',600)
        self.put('OFFERS','qty',40)
        self.put('OFFERS','next',950)
        for i,(price,qty) in enumerate(zip((922,945,960,940,970),(50,50,30,60,40))):
            self.put('HISTORY','past',price,i)
            self.put('HISTORY','size',qty,i)
        self.put('PROMPT','buyname','Mythril Ore')
        self.put('PROMPT','buyqty',40)
        self.put('PROMPT','wallet',100000)
        self.put('PROMPT','total',25200)
        self.put('PAID','wallet',74800)
        self.put('SELL','sellname','Mythril Ore')
        self.put('SELL','sellqty',40)
        self.put('SELL','amount',5)
        self.put('DONE','postname','Mythril Ore')
        self.put('DONE','postqty',40)
        self.put('DONE','postprice',916)

    def put(self,page,key,text,i=0):
        self.pages[page][tuple(offset(self.m[key]['box'],34*i))]=text

    def guard(self):
        if self.quit:
            raise Stop("focus lost")

    def point(self,xy):
        self.guard()
        return xy

    def sleep(self,seconds):
        self.guard()

    def frame(self):
        return Panel(self)

    def at(self,key):
        return self.positions[key]

    def click(self,xy,action='Left'):
        self.guard()
        self.actions.append((self.page,xy))
        rules={
          ('HOME',self.at('watch')):'OFFERS',('OFFERS',self.at('exit')):'HOME',
          ('OFFERS',self.at('history')):'HISTORY',('HISTORY',self.at('back')):'OFFERS',
          ('OFFERS',self.at('unit')):'PROMPT',('PROMPT',self.at('yes')):'PAID',
          ('PAID',(60,570)):'SELL',('SELL',self.at('amount')):'SELL',
          ('SELL',self.at('blur')):'SELL',('SELL',self.at('list')):'DONE',
          ('DONE',(60,570)):'HOME'}
        self.page=rules[(self.page,tuple(xy))]
        if self.page=='PAID':
            self.charged+=25200
        if self.page=='DONE':
            self.orders+=1

    def type_price(self,unit):
        assert self.page=='SELL'
        self.price=unit
        self.put('SELL','amount',unit)


class Workflow(unittest.TestCase):
    def setUp(self):
        self.pc=Client()
        self.r=Rules(rows=1,slots=1,passes=1)
        self.db=Ledger(':memory:')
        self.addCleanup(self.db.close)

    def trade(self,scan=False):
        ui=Screen(self.pc,self.pc.m,self.r,lambda msg:None,scan,FakeOCR())
        t=Trader(ui,self.r,self.db,lambda *args:None,scan)
        t.run()
        return t

    def test_whole_cycle(self):
        t=self.trade()
        self.assertEqual(self.pc.page,'HOME')
        self.assertEqual((self.pc.charged,self.pc.orders,self.pc.price),(25200,1,916))
        self.assertEqual(t.projected,9608)
        self.assertEqual(self.db.all()[0]['status'],'LISTED')

    def test_scan_has_no_submission(self):
        self.trade(True)
        self.assertEqual(self.pc.page,'HOME')
        self.assertEqual(self.pc.charged,0)
        self.assertEqual(self.pc.orders,0)
        self.assertEqual(len(self.pc.actions),4)

    def test_scan_without_checkout_map(self):
        del self.pc.m['yes']
        self.trade(True)
        with self.assertRaises(Stop):
            self.trade()

    def test_mismatch_prevents_purchase(self):
        for field,value in [('total',25201),('total',24000),('buyname','Gold Ore'),
                            ('wallet',22000),('buyqty',44)]:
            with self.subTest(field=field):
                self.pc=Client()
                self.pc.put('PROMPT',field,value)
                with self.assertRaises(Stop):
                    self.trade()
                self.assertEqual(self.pc.charged,0)
                self.assertFalse(self.db.all())

    def test_missing_seller(self):
        self.pc.labels['PAID']=[]
        with self.assertRaises(Stop):
            self.trade()
        self.assertEqual(self.pc.orders,0)
        self.assertEqual(self.db.all()[0]['status'],'BOUGHT')

    def test_wallet_mismatch(self):
        self.pc.put('PAID','wallet',74000)
        with self.assertRaises(Stop):
            self.trade()
        self.assertEqual(self.db.all()[0]['status'],'RESERVED')
        self.assertEqual(self.pc.orders,0)

    def test_wrong_stack(self):
        self.pc.put('SELL','sellqty',42)
        with self.assertRaises(Stop):
            self.trade()
        self.assertEqual(self.pc.orders,0)

    def test_wrong_item(self):
        self.pc.put('SELL','sellname','Oak Log')
        with self.assertRaises(Stop):
            self.trade()
        self.assertEqual(self.pc.orders,0)

    def test_stale_ask(self):
        self.pc.type_price=lambda n:None
        with self.assertRaises(Stop):
            self.trade()
        self.assertEqual(self.pc.orders,0)

    def test_unconfirmed_listing(self):
        self.pc.put('DONE','postprice',910)
        with self.assertRaises(Stop):
            self.trade()
        self.assertEqual(self.pc.orders,1)
        self.assertEqual(self.db.all()[0]['status'],'POSTING')

    def test_walk_back_when_repriced(self):
        ui=Screen(self.pc,self.pc.m,self.r,lambda msg:None,False,FakeOCR())
        from market import price
        q=price(ui.scan()[0],self.r)
        self.pc.put('OFFERS','unit',650)
        self.assertIsNone(ui.checkout(q))
        self.assertEqual(self.pc.page,'HOME')
        self.assertEqual(self.pc.charged,0)

    def test_price_changes_during_ocr(self):
        ui=Screen(self.pc,self.pc.m,self.r,lambda msg:None,False,FakeOCR())
        self.pc.page='PROMPT'
        initial=self.pc.frame()
        self.pc.put('PROMPT','total',85200)
        with self.assertRaises(Stop):
            ui.unchanged(initial,['total'])
        self.assertEqual(self.pc.charged,0)

    def test_no_focus(self):
        self.pc.quit=True
        with self.assertRaises(Stop):
            self.trade()
        self.assertFalse(self.pc.actions)

    def test_bad_geometry(self):
        self.pc.m['home']['box']=[-15,25,125,10]
        with self.assertRaises(Stop):
            validate(self.pc.m,self.r,False)


class DesktopTests(unittest.TestCase):
    def test_windows_sizes(self):
        self.assertEqual(C.sizeof(desktop.Input),40 if C.sizeof(C.c_void_p)==8 else 28)
        self.assertEqual(C.sizeof(desktop.BitmapInfo),44)

    def test_stop_releases_held_keys(self):
        pc=desktop.Desktop.__new__(desktop.Desktop)
        pc.held=[]
        pc.safe=lambda:None
        pc.guard=lambda:None
        events=[]
        pc.sleep=lambda n:(_ for _ in ()).throw(Stop('lost focus'))
        with patch.object(desktop,'send',lambda ev:events.append(ev.data.keyboard.flags)):
            with self.assertRaises(Stop):
                pc.type_price(916)
        self.assertEqual(events,[8,10])
        self.assertFalse(pc.held)
