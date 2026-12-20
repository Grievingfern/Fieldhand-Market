"""Private server screen layouts and the order-handling state machine."""
import time
from market import Book, Stop
from vision import OCR, Frame, Unreadable, center, offset, fit

# Descriptions double as setup instructions in the map editor.
PANELS={
'1   Watch list':[
 ('home','label','List heading','Drag around the fixed Wish List heading. Keep row values outside the box.'),
 ('watch','name','First item','Drag around the first item name. Leave room to the right for longer names.'),
 ('watch2','name','Second item','Drag around the second name at the same height as the first box. This sets row spacing.')],
'2   Listings':[
 ('title','name','Item name','Select only the item name above its offers. Leave room for longer names.'),
 ('unit','number','Lowest unit price','Select the first unit price, excluding icons. Leave enough width for larger prices.'),
 ('qty','number','Stack quantity','Select only the first offer quantity.'),
 ('next','number','Second unit price','Select the second offer unit price. Sort cheapest first.'),
 ('history','label','History button','Drag tightly around the button or icon that opens recent sales.'),
 ('exit','label','Close listings','Drag tightly around the close control that returns to the watch list.')],
'3   History':[
 ('past','number','Latest unit price','Select the top completed sale unit price.'),
 ('size','number','Latest quantity','Select the quantity on the same history row.'),
 ('past2','number','Next sale price','Select the second sale unit price to measure the spacing of five visible rows.'),
 ('back','label','Close history','Select the control that returns to the current offers.')],
'4   Checkout':[
 ('buyname','name','Purchase item','Select the item name visible during final checkout, without icons, labels or quantity.'),
 ('buyqty','number','Purchase quantity','Select the exact number of units you are buying.'),
 ('total','number','Total incl. fees','Select the FINAL total including purchase fees. Only digits and thousands commas.'),
 ('wallet','number','Gil balance','Select the HUD balance that stays visible before and after buying. Leave room for all digits.'),
 ('yes','label','Confirm purchase','Select the final Buy or Yes button. Do not click it during setup.')],
'5   Sell form':[
 ('sellname','name','Item for sale','Select the item name on the retainer sale form.'),
 ('sellqty','number','Quantity for sale','Select the whole stack quantity on the sale form.'),
 ('amount','number','Unit price input','Select the editable per-unit asking price, with room for all digits. Its center must be clickable.'),
 ('blur','label','Form heading','Select an inert heading on the form. Clicking here must finish editing the price.'),
 ('list','label','Post listing','Select the last button that posts the stack for sale. Do not click it during setup.')],
'6   Posted items':[
 ('receipt','label','Listings heading','Select a unique heading visible only on the retainer list after posting.'),
 ('postname','name','First listed item','Select the first listed item name. Allow room for longer names.'),
 ('postqty','number','First listed quantity','Select the first listed stack quantity.'),
 ('postprice','number','First asking price','Select the first listed price per unit, excluding icons.'),
 ('post2','name','Second listed item','Select the name on the second line to set spacing for all rows.')]}
ROUTES={'7   To retainer':'to_sale','8   Back to market':'to_home'}
FIELDS={key:(kind,title,desc) for panel in PANELS.values() for key,kind,title,desc in panel}
SCAN_FIELDS=[k for fields in list(PANELS.values())[:3] for k,*_ in fields]
STEPS=('Left','Right','Double')


def stride(layout,a,b):
    delta=center(layout[b]['box'])[1]-center(layout[a]['box'])[1]
    if not 10<=delta<=150:
        raise Stop('Mark two consecutive rows from top to bottom.')
    return delta


def validate(layout,rules,scan):
    need=SCAN_FIELDS if scan else list(FIELDS)
    missing=[FIELDS[key][1] for key in need if key not in layout]
    if missing:
        raise Stop('Map the screen first. Missing '+', '.join(missing[:3])+'.')
    dims=layout['screen']
    for key in need:
        fit(layout[key]['box'],dims)
        if FIELDS[key][0]=='label' and 'ref' not in layout[key]:
            raise Stop('Recapture '+FIELDS[key][1])
    for a,b,count in [('watch','watch2',rules.rows),('past','past2',5)]:
        fit(offset(layout[a]['box'],stride(layout,a,b)*(count-1)),dims)
    fit(offset(layout['size']['box'],stride(layout,'past','past2')*4),dims)
    if scan:
        return
    stride(layout,'postname','post2')
    for r in ROUTES.values():
        if not 1<=len(layout.get(r,[]))<=24:
            raise Stop('Map both navigation paths for automatic trading.')
        for step in layout[r]:
            if step['action'] not in STEPS or not .3<=step['wait']<=12:
                raise Stop('Check your path steps.')
            fit(step['box'],dims)
            x,y=step['point']
            if not 0<=x<dims[0] or not 0<=y<dims[1]:
                raise Stop('Navigation step falls outside the game.')


class Screen:
    """The only mode that can send input. The scanner never calls checkout."""
    def __init__(self,pc,layout,rules,log,scan=False,ocr=None):
        validate(layout,rules,scan)
        self.pc,self.m,self.r,self.log=pc,layout,rules,log
        self.scan_only=scan
        self.ocr=ocr or OCR()
        self.sleep=pc.sleep
        self.guard=pc.guard
        self.wait=float(layout.get('wait',1.5))
        if not .5<=self.wait<=12:
            raise Stop('Use a panel delay of 0.5 to 12 seconds.')
        self.before=None

    def field(self,key,frame,dy=0,variant=0):
        box=offset(self.m[key]['box'],dy)
        self.guard()
        self.pc.point(center(box))
        try:
            value=self.ocr.read(frame.crop(box),FIELDS[key][0],variant)
        except Unreadable as err:
            raise Unreadable(FIELDS[key][1]+' — '+str(err)) from err
        self.guard()
        return value

    def expect(self,field,frame=None):
        frame=frame or self.pc.frame()
        anchor=self.m[field] if isinstance(field,str) else field
        if not frame.matches(anchor):
            name=FIELDS[field][1] if isinstance(field,str) else 'navigation landmark'
            raise Stop('Screen changed. Could not verify '+name+'.')
        return frame

    def unchanged(self,frame,keys):
        # Catch prices or item labels that changed while OCR was running.
        now=self.pc.frame()
        for key in keys:
            box=self.m[key]['box']
            old=frame.crop(box)
            new=now.crop(box)
            if old==new:
                continue
            if isinstance(old,Frame) and isinstance(new,Frame):
                differences=[abs(x-y) for x,y in zip(old.data,new.data)]
                if sum(differences)<6*len(differences) and sum(x>40 for x in differences)<5:
                    continue
            raise Stop('A field changed during verification. No confirmation click sent.')

    def button(self,key,delay=None):
        if self.scan_only and key not in ('history','back','exit'):
            raise Stop('Scan mode cannot submit orders.')
        self.expect(key)
        self.pc.click(center(self.m[key]['box']))
        self.sleep(self.wait if delay is None else delay)

    def path(self,key):
        if self.scan_only:
            raise Stop('Navigation to trading controls is disabled in scan mode.')
        for index,step in enumerate(self.m[key],1):
            try:
                self.expect(step)
                self.pc.click(step['point'],step['action'])
                self.sleep(step['wait'])
            except Stop as err:
                raise Stop(f'Path {key} stopped at step {index}. {err}') from err

    def watch(self,i):
        frame=self.expect('home')
        delta=stride(self.m,'watch','watch2')*i
        name=self.field('watch',frame,delta)
        self.expect('home')
        self.pc.click(center(offset(self.m['watch']['box'],delta)))
        self.sleep(self.wait)
        return name

    def offers(self,name,variant=0):
        frame=self.expect('exit')
        self.expect('history',frame)
        if self.field('title',frame,variant=variant).casefold()!=name.casefold():
            raise Stop('Item name changed between the watch list and offers.')
        return tuple(self.field(key,frame,variant=variant) for key in ('unit','qty','next'))

    def history(self):
        self.button('history')
        frame=self.expect('back')
        delta=stride(self.m,'past','past2')
        try:
            prices=tuple(self.field('past',frame,n*delta) for n in range(5))
            volumes=tuple(self.field('size',frame,n*delta) for n in range(5))
        finally:
            self.button('back')
            self.expect('exit')
        return prices,volumes

    def scan(self):
        found=[]
        for i in range(self.r.rows):
            try:
                name=self.watch(i)
            except Unreadable as err:
                self.log(f'Row {i+1} skipped. {err}')
                continue
            try:
                first=self.offers(name)
                prices,volumes=self.history()
                if self.offers(name)!=first:
                    self.log(name+' changed during scan. Skipping.')
                elif all(x>0 for x in (*first,*prices,*volumes)):
                    found.append(Book(name,*first,prices,volumes,i))
                    self.log(f'{name}   ·   {first[1]} at {first[0]:,} each')
            except Unreadable as err:
                self.log(name+' skipped. '+str(err))
            self.button('exit')
            self.expect('home')
        if not found:
            raise Stop('No valid records. Check field boxes, five history rows and OCR.')
        return found

    def read_checkout(self,pick,variant):
        frame=self.expect('yes')
        name,qty,total,wallet=(self.field(k,frame,variant=variant) for k in
                                ('buyname','buyqty','total','wallet'))
        if name.casefold()!=pick.name.casefold() or qty!=pick.book.qty:
            raise Stop('Checkout item or quantity changed. Purchase canceled.')
        if wallet<total or total>pick.cost or total<=0:
            raise Stop('Insufficient funds or unexpected total.')
        self.unchanged(frame,('buyname','buyqty','total','wallet'))
        return total,wallet

    def checkout(self,pick):
        if self.scan_only:
            raise Stop('Scan mode cannot buy.')
        b=pick.book
        name=self.watch(b.row)
        if name.casefold()!=b.name.casefold():
            raise Stop('The order of the watch list changed.')
        first=(b.unit,b.qty,b.competitor)
        if self.offers(name)!=first or self.history()!=(b.prices,b.volumes) or self.offers(name,1)!=first:
            self.button('exit')
            self.expect('home')
            return None
        self.expect('exit')
        self.pc.click(center(self.m['unit']['box']))
        self.sleep(self.wait)
        total,self.before=self.read_checkout(pick,0)
        return total

    def buy(self,pick,charge):
        if self.scan_only or self.read_checkout(pick,1)!=(charge,self.before):
            raise Stop('Checkout readings disagree. Verify in Orders.')
        self.button('yes')
        frame=self.pc.frame()
        if frame.matches(self.m['yes']):
            raise Stop('Purchase prompt still visible. Check inventory and Orders.')
        expected=self.before-charge
        for variant in (0,1):
            if self.field('wallet',self.pc.frame(),variant=variant)!=expected:
                raise Stop('Wallet change unverified. Inspect the transaction in Orders.')
        self.before=None

    def verify_form(self,pick,check_price=False,variant=0):
        frame=self.expect('list')
        self.expect('blur',frame)
        name=self.field('sellname',frame,variant=variant)
        qty=self.field('sellqty',frame,variant=variant)
        if name.casefold()!=pick.name.casefold() or qty!=pick.book.qty:
            raise Stop('Wrong inventory slot or stack merged. Your purchase is in Orders.')
        if check_price and self.field('amount',frame,variant=variant)!=pick.ask:
            raise Stop('Asking price does not match. Listing canceled.')
        if check_price:
            self.unchanged(frame,('sellname','sellqty','amount'))

    def prepare_sale(self,pick):
        self.path('to_sale')
        self.verify_form(pick)
        self.pc.click(center(self.m['amount']['box']))
        self.sleep(.3)
        self.expect('list')
        self.pc.type_price(pick.ask)
        self.sleep(.2)
        self.button('blur',.55)
        self.verify_form(pick,True)

    def post(self,pick):
        if self.scan_only:
            raise Stop('Scan mode cannot post.')
        self.verify_form(pick,True,1)
        self.button('list')
        screen=self.expect('receipt')
        if screen.matches(self.m['list']):
            raise Stop('Sale form did not close. Check Orders.')
        step=stride(self.m,'postname','post2')
        for i in range(20):
            dy=i*step
            if any(self.m[k]['box'][1]+self.m[k]['box'][3]+dy>screen.h
                   for k in ('postname','postqty','postprice')):
                break
            try:
                name=self.field('postname',screen,dy)
                if name.casefold()!=pick.name.casefold():
                    continue
                if self.field('postqty',screen,dy)==pick.book.qty and self.field('postprice',screen,dy)==pick.ask:
                    return
            except Unreadable:
                continue
        raise Stop('Listing was submitted but not verified. Inspect Orders before restarting.')

    def home(self):
        self.path('to_home')
        self.expect('home')
