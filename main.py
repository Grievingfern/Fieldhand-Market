"""Fieldhand Market, a local desktop market-board prototype."""
import json
import os
from pathlib import Path
import queue
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
from dataclasses import asdict

import desktop
from mapping import Mapper, label, btn, BG, CARD, TEXT, DARK, MINT, GOLD, MUTED, LINE
from market import Rules, Ledger, Trader, Practice, Stop, demo_books, price, choose
from screen import Screen, validate, FIELDS
from vision import locate_ocr

RED='#ffa79e'
UI='Segoe UI' if desktop.WIN else 'Liberation Sans'
MONO='Consolas' if desktop.WIN else 'DejaVu Sans Mono'

def frame(parent,color=CARD,**kw):
    return tk.Frame(parent,bg=color,**kw)


def tree(parent,columns,lines=8):
    t=ttk.Treeview(parent,columns=[x[0] for x in columns],show='headings',height=lines,
                   selectmode='browse')
    for name,w,align in columns:
        t.heading(name,text=name,anchor=align)
        t.column(name,width=w,minwidth=48,anchor=align)
    t.tag_configure('chosen',foreground=MINT)
    t.tag_configure('wait',foreground=GOLD)
    t.tag_configure('skip',foreground=MUTED)
    t.pack(fill='both',expand=True)
    return t


class Market:
    def __init__(self,root,folder=None):
        self.root=root
        self.path=folder or Path(os.environ.get('LOCALAPPDATA',Path.home()/'.local'/'share'))/'FieldhandMarket'
        self.path.mkdir(parents=True,exist_ok=True)
        self.dbpath=self.path/'orders.sqlite'
        self.cfg=self.path/'market.json'
        self.practice_only='--practice' in sys.argv or not desktop.WIN
        self.rules=Rules()
        self.mapping={}
        self.job=None
        self.closing=False
        self.scanned=False
        self.events=queue.Queue()
        self.stop=threading.Event()
        self.run_type='Practice'
        self.table_source='Practice data'
        self.summaries=[]
        self.error=None
        self.busy=[]
        self.status=tk.StringVar(value='Practice data')
        if self.cfg.exists():
            try:
                config=json.loads(self.cfg.read_text(encoding='utf-8'))
                self.rules=Rules(**config['rules'])
                self.mapping=config['map']
                if not isinstance(self.mapping,dict):
                    raise ValueError()
            except (OSError,ValueError,TypeError,KeyError):
                self.mapping={}
                self.error='Settings are unreadable. Back up market.json and reset it before using live mode.'
                self.practice_only=True
        root.title('Fieldhand Market   /   FFXIV')
        root.configure(bg=BG)
        root.protocol('WM_DELETE_WINDOW',self.quit)
        root.bind('<F9>',lambda _:self.cancel())
        root.bind('<Escape>',lambda _:self.cancel() if self.job else None)
        self.size=min(1.7, max(.82,root.winfo_fpixels('1i')/96),
                    root.winfo_screenwidth()/1060,(root.winfo_screenheight()-72)/720)
        self.p=lambda n:round(n*self.size)
        self.font=lambda n,b=False,m=False:(MONO if m else UI,-self.p(n),'bold' if b else 'normal')
        root.option_add('*Font',self.font(14))
        self.theme()
        self.draw()
        self.samples()
        self.update_controls()
        self.log(self.error or 'Example offers loaded. Practice trades use simulated gil only.',GOLD)
        self.log('Use Screen setup to map your client. Scan checks the market without submitting trades.')
        root.update_idletasks()
        root.minsize(self.p(976),min(root.winfo_reqheight(),root.winfo_screenheight()-86))
        root.geometry(f'{max(root.winfo_reqwidth(),self.p(1030))}x{min(root.winfo_reqheight(),root.winfo_screenheight()-85)}')
        root.after(40,self.poll)

    def theme(self):
        s=ttk.Style()
        s.theme_use('clam')
        s.configure('Treeview',background=CARD,foreground=TEXT,fieldbackground=CARD,font=self.font(14),
                    borderwidth=0,rowheight=self.p(29),relief='flat',lightcolor=CARD,darkcolor=CARD)
        s.map('Treeview',background=[('selected',LINE)],foreground=[('selected',TEXT)])
        s.configure('Treeview.Heading',foreground=MUTED,background='#23353c',relief='flat',
                    font=self.font(12,True),borderwidth=0,padding=self.p(7))
        s.map('Treeview.Heading',background=[('active',LINE)])

    def button(self,parent,name,fn,primary=False,track=True):
        b=btn(parent,name,fn,primary)
        b.configure(font=self.font(14,True),padx=self.p(12),pady=self.p(8),
                    disabledforeground='#65777b')
        if track:
            self.busy.append(b)
        return b

    def draw(self):
        p=self.p
        body=frame(self.root,BG,padx=p(22),pady=p(18))
        body.pack(fill='both',expand=True)
        header=frame(body,BG)
        header.pack(fill='x',pady=(0,p(16)))
        mark=tk.Canvas(header,width=p(45),height=p(45),bg=BG,highlightthickness=0)
        mark.pack(side='left',padx=(0,p(12)))
        mark.create_polygon(*map(p,[22,0,43,12,43,34,22,45,1,34,1,12]),fill='#2b493f')
        for j,h in enumerate((10,17,24)):
            mark.create_rectangle(p(10+j*9),p(33-h),p(15+j*9),p(33),fill=(MINT if j!=2 else GOLD),outline='')
        brand=frame(header,BG)
        brand.pack(side='left')
        label(brand,'Fieldhand Market',TEXT,self.font(24,True)).pack(anchor='w')
        label(brand,'FFXIV   /   PRIVATE SERVER',MUTED,self.font(11,True,True)).pack(anchor='w')
        for title,fn in [('Guide',self.guide),('Orders',self.orders),('Screen setup',self.setup),('Limits',self.settings)]:
            self.button(header,title,fn).pack(side='right',padx=(p(6),0))
        strip=frame(body,BG)
        strip.pack(fill='x',pady=(0,p(13)))
        self.stats=[]
        for i,(title,col) in enumerate([('RUN BUDGET',TEXT),('SPENT OR RESERVED',GOLD),
                                        ('PROJECTED NET',MINT),('STACKS LISTED',TEXT)]):
            pane=frame(strip,CARD,padx=p(14),pady=p(11))
            pane.grid(row=0,column=i,sticky='nsew',padx=(p(8) if i else 0,0))
            strip.columnconfigure(i,weight=1,uniform='s')
            label(pane,title,MUTED,self.font(11,True,True)).pack(anchor='w')
            val=label(pane,'0',col,self.font(23,True))
            val.pack(anchor='w',pady=(p(3),0))
            self.stats.append(val)
        prices=frame(body,CARD)
        prices.pack(fill='both',expand=True)
        bar=frame(prices,CARD,padx=p(13),pady=p(10))
        bar.pack(fill='x')
        label(bar,'Market opportunities',TEXT,self.font(17,True)).pack(side='left')
        self.badge=label(bar,'',GOLD,self.font(13,True),textvariable=self.status)
        self.badge.pack(side='right')
        self.table=tree(prices,[('Item',p(183),'w'),('Stack',p(60),'center'),('Buy each',p(87),'e'),
              ('Total cost',p(107),'e'),('List each',p(91),'e'),('Est. net',p(103),'e'),
              ('Return',p(82),'e'),('Decision',p(145),'center')],8)
        self.table.bind('<<TreeviewSelect>>',self.details)
        self.detail=label(prices,'',MUTED,self.font(13),wraplength=p(930))
        self.detail.pack(fill='x',padx=p(13),pady=p(9))
        actions=frame(body,BG)
        actions.pack(fill='x',pady=p(13))
        self.practice_btn=self.button(actions,'Run practice',lambda:self.start('Practice'),True)
        self.scan_btn=self.button(actions,'Scan market',lambda:self.start('Scan'))
        self.trade_btn=self.button(actions,'Start auto-trade',lambda:self.start('Trade'))
        stop=self.button(actions,'Stop    /    F9',self.cancel,track=False)
        stop.configure(bg='#452c30',fg=RED)
        for i,c in enumerate((self.practice_btn,self.scan_btn,self.trade_btn,stop)):
            actions.columnconfigure(i,weight=1,uniform='buttons')
            c.grid(row=0,column=i,sticky='ew',padx=(p(8) if i else 0,0))
            c.configure(pady=p(11))
        logpanel=frame(body,CARD,padx=p(13),pady=p(10))
        logpanel.pack(fill='x')
        line=frame(logpanel)
        line.pack(fill='x')
        label(line,'Session log',TEXT,self.font(15,True)).pack(side='left')
        self.readiness=label(line,'',MUTED,self.font(12))
        self.readiness.pack(side='right')
        self.logs=tk.Text(logpanel,bg=CARD,fg=MUTED,font=self.font(12,False,True),height=4,width=12,
                         highlightthickness=0,bd=0,spacing1=p(3),wrap='word',state='disabled')
        self.logs.pack(fill='x',pady=(p(5),0))
        for col in (GOLD,RED,MINT,MUTED):
            self.logs.tag_configure(col,foreground=col)

    def log(self,text,col=MUTED):
        self.logs.configure(state='normal')
        if self.logs.index('end-1c')!='1.0':
            self.logs.insert('end','\n')
        self.logs.insert('end',time.strftime('%H:%M:%S')+'   ',MUTED)
        self.logs.insert('end',text,col)
        if int(self.logs.index('end-1c').split('.')[0])>400:
            self.logs.delete('1.0','2.0')
        self.logs.see('end')
        self.logs.configure(state='disabled')

    def amounts(self,spent=0,projected=0,listed=0):
        for w,value in zip(self.stats,[f'{self.rules.budget:,} gil',f'{spent:,} gil',
                               f'{projected:,} gil',f'{listed} / {self.rules.slots}']):
            w.configure(text=value)

    def samples(self):
        self.amounts()
        self.status.set('Practice data')
        quotes=[price(b,self.rules) for b in demo_books()]
        self.populate(quotes,choose(quotes,self.rules.budget,self.rules.slots))

    def populate(self,quotes,group):
        self.table.delete(*self.table.get_children())
        self.summaries=sorted(quotes,key=lambda q:(q not in group,bool(q.reason),-q.profit))
        for i,q in enumerate(self.summaries):
            verdict=q.reason or ('Selected' if q in group else 'Outside plan')
            self.table.insert('','end',iid=str(i),tags=('chosen' if q in group else 'skip' if q.reason else 'wait',),
                values=(q.name,q.book.qty,f'{q.book.unit:,}',f'{q.cost:,}',f'{q.ask:,}',f'{q.profit:+,}',
                        f'{q.profit/q.cost:+.1%}',verdict))
        if group:
            s=sum(q.cost for q in group)
            p=sum(q.profit for q in group)
            text=f'Best combination   ·   {len(group)} stacks   /   {s:,} gil cost   /   {p:,} gil projected net if sold.'
        else:
            text='No stack passed the current limits.'
        self.detail.configure(text=text)

    def details(self,_):
        found=self.table.selection()
        if not found or not self.summaries:
            return
        b=self.summaries[int(found[0])].book
        sales='  ·  '.join(f'{n:,}' for n in b.prices)
        self.detail.configure(text=f'{b.name}     Next ask {b.competitor:,}    /    Last five prices {sales}    /    {sum(b.volumes):,} units sold')

    def update_controls(self):
        active=self.job is not None
        for w in self.busy:
            w.configure(state='disabled' if active else 'normal')
        if self.practice_only:
            self.scan_btn.configure(state='disabled')
            self.trade_btn.configure(state='disabled')
        n=sum(k in self.mapping for k in FIELDS)
        ocr='OCR ready' if locate_ocr() else 'Tesseract needed for live mode'
        self.readiness.configure(text=f'{"Practice only    /    " if self.practice_only else ""}{ocr}    /    {n} of {len(FIELDS)} fields mapped')

    def write(self,rules,layout):
        if self.error:
            raise Stop(self.error)
        temp=self.cfg.with_suffix('.tmp')
        temp.write_text(json.dumps({'map':layout,'rules':asdict(rules)},indent=2),encoding='utf-8')
        os.replace(temp,self.cfg)
        self.rules,self.mapping=rules,layout
        self.scanned=False
        self.update_controls()

    def setup(self):
        def saved(layout):
            self.write(self.rules,layout)
            self.log('Screen layout saved locally. Run a scan before automatic trading.',MINT)
        Mapper(self.root,self.mapping,saved)

    def modal(self,name):
        d=tk.Toplevel(self.root,bg=BG)
        d.title('Fieldhand   /   '+name)
        d.transient(self.root)
        d.grab_set()
        d.geometry(f'+{self.root.winfo_rootx()+25}+{self.root.winfo_rooty()+30}')
        form=frame(d,BG,padx=20,pady=16)
        form.pack(fill='both',expand=True)
        label(form,name,TEXT,self.font(21,True)).pack(fill='x',pady=(0,11))
        d.bind('<Escape>',lambda _:d.destroy())
        return form,d

    def settings(self):
        f,d=self.modal('Trading limits')
        grid=frame(f,CARD,padx=12,pady=10)
        grid.pack(fill='x')
        entries={}
        labels=['Budget per run (max 100,000)','Limit per stack incl. fees','Minimum net per stack',
                'Minimum return (%)','Buyer fee (%)','Seller fee (%)','Available listing slots (1–10)',
                'Market sweeps (1–60)','Seconds between sweeps','Watch list rows (1–10)']
        values=asdict(self.rules)
        values['wait']=self.mapping.get('wait',1.5)
        labels.append('Seconds for each panel to open')
        for i,((key,v),name) in enumerate(zip(values.items(),labels)):
            label(grid,name,MUTED,self.font(14)).grid(row=i,column=0,sticky='w',pady=4,padx=(0,28))
            e=tk.Entry(grid,width=12,justify='right',bg=DARK,fg=TEXT,font=self.font(14),
                       insertbackground=MINT,bd=0)
            e.insert(0,str(v))
            e.grid(row=i,column=1,pady=3,ipady=4,ipadx=6)
            entries[key]=e
        def save():
            try:
                params={k:int(v.get().strip().replace(',','')) for k,v in entries.items() if k!='wait'}
                delay=float(entries['wait'].get())
                if not .5<=delay<=12:
                    raise Stop('Set the panel delay between 0.5 and 12 seconds.')
                self.write(Rules(**params),dict(self.mapping,wait=delay))
            except Exception as e:
                return messagebox.showerror('Settings',str(e),parent=d)
            self.samples()
            self.log('Limits saved. Showing practice data until your next scan.',MINT)
            d.destroy()
        label(f,'Fees are assumptions. Use the rates shown on your server.',GOLD,self.font(13)).pack(fill='x',pady=10)
        self.button(f,'Save limits',save,True,False).pack(anchor='e')

    def orders(self):
        f,d=self.modal('Live orders')
        stat=label(f,'',MINT,self.font(14,True))
        stat.pack(fill='x',pady=(0,10))
        t=tree(f,[('Item',160,'w'),('Qty',50,'e'),('Spent',100,'e'),('List each',95,'e'),
                  ('Status',125,'center'),('Net received',113,'e'),('Realized',100,'e')],10)
        note=label(f,'Select a live order to reconcile it with the game. Practice orders are separate.',
                      MUTED,self.font(13),wraplength=710)
        note.pack(fill='x',pady=10)
        rows={}
        def refresh():
            t.delete(*t.get_children())
            db=Ledger(self.dbpath)
            try:
                all_rows=db.all()
            finally:
                db.close()
            rows.clear()
            gain=0
            for r in all_rows:
                rows[str(r['id'])]=r
                realized=paid='—'
                if r['status']=='SOLD':
                    value=r['payout']-r['cost']
                    gain+=value
                    paid=f"{r['payout']:,}"
                    realized=f'{value:+,}'
                t.insert('','end',iid=str(r['id']),values=(r['item'],r['qty'],f"{r['cost']:,}",
                    f"{r['ask']:,}",r['status'],paid,realized))
            stat.configure(text=f'Confirmed profit   {gain:+,} gil    /    {len(rows)} lifetime orders')
        def change(new):
            if not t.selection():
                return
            r=rows[t.selection()[0]]
            old=r['status']
            payout=None
            if new=='SOLD':
                payout=simpledialog.askinteger('Whole stack','How much net gil did you actually receive after fees?\nEnter 0 for a complete loss.',
                                               parent=d,minvalue=0,maxvalue=999999999)
                if payout is None:
                    return
            msg={'LISTED':'I verified the listing on my retainer.','VOID':'I verified no gil was spent.',
                 'SOLD':'I checked the actual net proceeds.'}[new]
            if not messagebox.askyesno('Confirm order update',f"{r['item']} × {r['qty']}\n{msg}\n\nRecord this change?",parent=d):
                return
            db=Ledger(self.dbpath)
            try:
                db.change(r['id'],old,new,payout)
            except Stop as e:
                messagebox.showerror('Cannot update',str(e),parent=d)
            finally:
                db.close()
            refresh()
        row=frame(f,BG)
        row.pack(fill='x')
        for text,state in [('No purchase','VOID'),('Verified listed','LISTED'),('Record proceeds','SOLD')]:
            self.button(row,text,lambda s=state:change(s),False,False).pack(side='left',padx=(0,6))
        self.button(row,'Done',d.destroy,True,False).pack(side='right')
        refresh()

    def guide(self):
        f,d=self.modal('First run')
        for title,copy in [
          ('1    Run practice','Try the simulated market. Selected stacks maximize projected net gil across the sample offers within your budget. Nothing is spent in game.'),
          ('2    Set your limits','Check the fees, visible watch list rows and your free retainer slots. Use plain materials without quality variants. Start with a small stack and one slot.'),
          ('3    Map your screen','Open the game in borderless mode. In Screen setup, capture the watch list, listings and history panels. Draw the boxes and check the text readings. See README.txt for the full walk-through.'),
          ('4    Scan before trading','Open your watch list and use Scan market. It navigates the mapped buttons without submitting orders. Confirm the numbers against the game.'),
          ('5    Enable the full cycle','Map checkout, selling, the posted list and both navigation paths. Start auto-trade authorizes purchases for one run. Keep the game focused. F9 or Esc stops it.'),
          ('6    Reconcile sales','Orders records live purchases and listings. After an item sells, record the net received to calculate realized profit and release that item for another run.')]:
            label(f,title,MINT,self.font(14,True)).pack(fill='x')
            label(f,copy,MUTED,self.font(14),wraplength=self.p(545)).pack(fill='x',pady=(3,11))
        self.button(f,'Got it',d.destroy,True,False).pack(anchor='e')

    def emit(self,k,v):
        self.events.put((k,v))

    def start(self,mode):
        if self.job or self.closing:
            return
        if mode!='Practice':
            try:
                if self.practice_only:
                    raise Stop('For live operation use the standard launcher on Windows.')
                if not locate_ocr():
                    raise Stop('Install Tesseract with English data. See README.txt.')
                validate(self.mapping,self.rules,mode=='Scan')
                if mode=='Trade':
                    if not self.scanned:
                        raise Stop('Scan the market with the current settings and map first.')
                    db=Ledger(self.dbpath)
                    try:
                        if db.uncertain():
                            raise Stop('Review the interrupted order in Orders first.')
                    finally:
                        db.close()
                    r=self.rules
                    if not messagebox.askyesno('Enable live purchases for this run?',
                           f'Authorize up to {r.budget:,} gil including fees, with a {r.per_stack:,} gil stack limit and up to {r.slots} listings?\n\n'
                           'The bot clicks Buy and posts items through your retainer. OCR and mapped clicks can fail. Watch the run and keep F9 ready.\n\n'
                           'Focus the game with your watch list open within 5 seconds.',parent=self.root,default='no'):
                        return
            except Exception as e:
                self.log(str(e),RED)
                return
        self.amounts()
        self.stop.clear()
        self.run_type=mode
        self.scanned=False
        self.status.set('Practice   ·   simulated' if mode=='Practice' else 'Focus game within 5s')
        if mode!='Practice':
            self.table.delete(*self.table.get_children())
            self.detail.configure(text='Keep the watch list open. F9 stops the run.')
        self.job=threading.Thread(target=self.worker,args=(mode,),daemon=False)
        self.update_controls()
        self.job.start()

    def worker(self,mode):
        db=None
        failure=None
        try:
            if mode=='Practice':
                api=Practice(self.stop)
                db=Ledger(':memory:')
            else:
                self.emit('log','Switch to the game with the watch list open. F9 cancels.')
                for n in range(5,0,-1):
                    self.emit('status',f'Focus game   ·   {n}s')
                    for i in range(20):
                        if self.stop.wait(.05) or desktop.stop_key():
                            raise Stop('Canceled.')
                self.emit('status','Live scan' if mode=='Scan' else 'Live auto-trade')
                pc=desktop.Desktop(self.stop,self.mapping.get('screen'))
                api=Screen(pc,self.mapping,self.rules,lambda m:self.emit('log',m),mode=='Scan')
                db=Ledger(self.dbpath)
            Trader(api,self.rules,db,self.emit,mode=='Scan').run()
        except Exception as e:
            failure=str(e) or type(e).__name__
        finally:
            if db:
                db.close()
            self.emit('done',(mode,failure))

    def cancel(self):
        if self.job:
            self.stop.set()
            self.status.set('Stopping…')

    def poll(self):
        if self.job and not self.practice_only and desktop.stop_key():
            self.stop.set()
        if self.closing and (not self.job or not self.job.is_alive()):
            self.root.destroy()
            return
        while not self.events.empty():
            k,v=self.events.get_nowait()
            if k=='status': self.status.set(v)
            elif k=='log': self.log(v)
            elif k=='stats': self.amounts(*v)
            elif k=='quotes': self.populate(*v)
            elif k=='done':
                mode,fail=v
                self.job=None
                self.scanned=mode=='Scan' and not fail
                self.update_controls()
                if fail:
                    self.status.set(mode+'   ·   stopped')
                    self.log(fail,RED)
                    if mode=='Trade':
                        self.log('Check live Orders and your character before starting again.',GOLD)
                else:
                    self.status.set({'Scan':'Scan complete','Practice':'Practice   ·   simulated','Trade':'Live run complete'}[mode])
                    if mode=='Practice':
                        self.log('Simulation ended. No live gil was used.',MINT)
        self.root.after(40,self.poll)

    def quit(self):
        self.closing=True
        self.cancel()
        self.root.withdraw()


if __name__=='__main__':
    desktop.dpi_aware()
    root=tk.Tk()
    instance=Market(root)
    try:
        root.mainloop()
    finally:
        instance.stop.set()
        if instance.job:
            instance.job.join(5)
