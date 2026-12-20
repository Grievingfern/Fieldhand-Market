"""Game layout editor. Full frames are kept in memory only."""
import copy
import threading
import tkinter as tk
from tkinter import ttk, messagebox
from desktop import Desktop
from vision import OCR, center
from market import Stop
from screen import PANELS, ROUTES, STEPS, FIELDS

BG, CARD, DARK = '#101a20','#1b2a30','#0d161a'
TEXT, MUTED, MINT, GOLD, LINE = '#edf4ef','#acc1c2','#96e4bb','#f8cd86','#35484e'


def label(frame,text='',color=TEXT,font=None,**kw):
    return tk.Label(frame,text=text,bg=frame['bg'],fg=color,font=font or ('TkDefaultFont',10),
                    anchor='w',justify='left',highlightthickness=0,bd=0,**kw)


def btn(frame,text,cmd,primary=False):
    return tk.Button(frame,text=text,command=cmd,relief='flat',bd=0,pady=7,padx=12,
                     bg=MINT if primary else LINE,fg=DARK if primary else TEXT,
                     activebackground=GOLD,activeforeground=DARK,highlightthickness=0,
                     cursor='hand2',font=('TkDefaultFont',10,'bold'))


class Mapper:
    def __init__(self,root,layout,save):
        self.root=root
        self.layout=copy.deepcopy(layout)
        self.save=save
        self.d=tk.Toplevel(root,bg=BG)
        d=self.d
        d.title('Market   /   Screen setup')
        d.transient(root)
        d.grab_set()
        d.geometry(f'{min(1260,d.winfo_screenwidth()-50)}x{min(810,d.winfo_screenheight()-85)}+22+24')
        self.group=tk.StringVar(value=next(iter(PANELS)))
        self.action=tk.StringVar(value='Left')
        self.delay=tk.StringVar(value='1.5')
        self.status=tk.StringVar(value='Choose a panel, then capture it in the game. Drag boxes around its fields.')
        self.info=tk.StringVar()
        self.frame=None
        self.pending=None
        self.drag=None
        self.after_id=None
        self.image=None
        self.fields=[]
        self.top=tk.Frame(d,bg=CARD,padx=12,pady=10)
        self.top.pack(fill='x')
        bar=self.top
        self.combo=ttk.Combobox(bar,width=21,values=list(PANELS)+list(ROUTES),
                                 state='readonly',textvariable=self.group)
        self.combo.pack(side='left')
        self.combo.bind("<<ComboboxSelected>>",lambda _:self.show_group())
        self.capture=btn(bar,'Capture in 5s',self.countdown,True)
        self.capture.pack(side='left',padx=8)
        btn(bar,'Save & close',self.finish,True).pack(side='right')
        btn(bar,'Reset',self.reset).pack(side='right',padx=8)
        self.stat=label(d,textvariable=self.status,color=GOLD)
        self.stat.pack(fill='x',padx=13,pady=9)
        content=tk.Frame(d,bg=BG)
        content.pack(fill='both',expand=True,padx=12,pady=(0,12))
        sidebar=tk.Frame(content,bg=CARD,padx=11,pady=12,width=285)
        sidebar.pack(side='left',fill='y',padx=(0,10))
        sidebar.pack_propagate(False)
        self.box=tk.Listbox(sidebar,height=7,bg=DARK,fg=TEXT,relief='flat',bd=0,
                    highlightthickness=0,selectbackground=MINT,selectforeground=DARK,
                    exportselection=False,font=('TkDefaultFont',10),activestyle='none')
        self.box.pack(fill='x',ipady=5)
        self.box.bind('<<ListboxSelect>>',lambda _:self.explain())
        label(sidebar,textvariable=self.info,wraplength=252,color=TEXT).pack(fill='x',pady=(12,8))
        self.test=btn(sidebar,'Check selected field',self.check)
        self.actions=tk.Frame(sidebar,bg=CARD)
        items=self.actions
        row=tk.Frame(items,bg=CARD)
        row.pack(fill='x')
        ttk.Combobox(row,state='readonly',textvariable=self.action,values=STEPS,width=8).pack(side='left')
        tk.Entry(row,textvariable=self.delay,width=5,relief='flat').pack(side='left',padx=8)
        label(row,'sec').pack(side='left')
        btn(items,'Remove last step',self.remove).pack(fill='x',pady=7)
        label(sidebar,'Tip   Scroll to the part of the image you need. Use Shift + wheel for horizontal scrolling.',
              color=MUTED,wraplength=250).pack(side='bottom',fill='x')
        container=tk.Frame(content,bg=DARK)
        container.pack(side='left',fill='both',expand=True)
        self.pic=tk.Canvas(container,bg=DARK,highlightthickness=0,cursor='crosshair')
        self.pic.grid(row=0,column=0,sticky='nsew')
        container.rowconfigure(0,weight=1)
        container.columnconfigure(0,weight=1)
        ys=ttk.Scrollbar(container,orient='vertical',command=self.pic.yview)
        ys.grid(row=0,column=1,sticky='ns')
        xs=ttk.Scrollbar(container,orient='horizontal',command=self.pic.xview)
        xs.grid(row=1,column=0,sticky='ew')
        self.pic.configure(xscrollcommand=xs.set,yscrollcommand=ys.set)
        self.pic.bind('<MouseWheel>',lambda e:self.pic.yview_scroll(-int(e.delta/120),'units'))
        self.pic.bind('<Shift-MouseWheel>',lambda e:self.pic.xview_scroll(-int(e.delta/120),'units'))
        self.pic.bind('<Button-1>',self.start)
        self.pic.bind('<B1-Motion>',self.motion)
        self.pic.bind('<ButtonRelease-1>',self.end)
        self.d.protocol('WM_DELETE_WINDOW',self.close)
        self.show_group()

    def close(self):
        if self.after_id:
            self.d.after_cancel(self.after_id)
        self.frame=self.image=None
        self.d.destroy()

    def finish(self):
        if self.pending:
            self.status.set('Finish the step by clicking its target or discard it by switching panels.')
            return
        try:
            self.save(self.layout)
        except Exception as e:
            self.status.set(str(e))
            return
        self.close()

    def reset(self):
        if messagebox.askyesno('Reset map','Clear the screen fields and navigation steps in this editor?',parent=self.d):
            self.layout={}
            self.show_group()

    def countdown(self,n=5):
        if n==5:
            self.capture.configure(state='disabled')
        if n:
            self.status.set(f'Focus the game now. Taking a local snapshot in {n} seconds. Keep the pointer off the controls.')
            self.after_id=self.d.after(1000,lambda:self.countdown(n-1))
            return
        self.after_id=None
        self.capture.configure(state='normal')
        try:
            pc=Desktop(threading.Event(),self.layout.get('screen'))
            frame=pc.frame()
            self.set_frame(frame)
            self.status.set('Captured. Return to this editor, choose a field and drag around it.')
        except Exception as e:
            self.status.set(str(e))

    def set_frame(self,frame):
        self.layout['screen']=[frame.w,frame.h]
        self.frame=frame
        self.pending=None
        self.image=tk.PhotoImage(data=frame.pgm(),format='PPM')
        self.pic.delete('all')
        self.pic.create_image(0,0,image=self.image,anchor='nw')
        self.pic.configure(scrollregion=(0,0,frame.w,frame.h))
        self.draw()

    def show_group(self):
        self.frame=self.image=self.pending=self.drag=None
        self.pic.delete('all')
        self.pic.configure(scrollregion=(0,0,0,0))
        self.pic.create_text(36,40,text='Capture the current game screen',font=('TkDefaultFont',16,'bold'),
                             anchor='nw',fill=TEXT)
        self.pic.create_text(36,89,text='Open the corresponding panel in FFXIV.\nReturn here and click Capture in 5s, then focus the game.\nThe snapshot stays on this computer.',
                    font=('TkDefaultFont',11),anchor='nw',fill=MUTED,width=490)
        self.populate(0)
        self.actions.pack_forget()
        self.test.pack_forget()
        if self.group.get() in ROUTES:
            self.actions.pack(fill='x')
        else:
            self.test.pack(fill='x')

    def populate(self,select):
        group=self.group.get()
        self.box.delete(0,'end')
        self.fields=[]
        if group in PANELS:
            for key,kind,title,desc in PANELS[group]:
                self.box.insert('end',('  +  ' if key in self.layout else '  ·  ')+title)
                self.fields.append(key)
        else:
            steps=self.layout.get(ROUTES[group],[])
            for i,s in enumerate(steps):
                self.box.insert('end',f"  {i+1:02d}    {s['action']}  {s['point']}   {s['wait']}s")
            self.box.insert('end','  +   New step')
            select=len(steps)
        self.box.selection_set(select)
        self.box.see(select)
        self.explain()

    def explain(self):
        i=self.box.curselection()
        if not i:
            return
        if self.fields:
            key=self.fields[i[0]]
            description=FIELDS[key][2]
            self.info.set(description+'\n\nDrag a box on the snapshot. A + means this field has been mapped.')
        else:
            start='After buying, open the sell form.' if ROUTES[self.group.get()]=='to_sale' else 'After posting, return to the watch list.'
            self.info.set(start+'\n\nFor each step, capture that screen. Drag around an unchanging label, then click the target on the snapshot. Perform the step yourself in game before capturing the next one.')
        self.draw()

    def xy(self,e):
        return int(self.pic.canvasx(e.x)),int(self.pic.canvasy(e.y))

    def start(self,e):
        if not self.frame:
            return
        x,y=self.xy(e)
        if not (0<=x<self.frame.w and 0<=y<self.frame.h):
            return
        if self.pending:
            try:
                wait=float(self.delay.get())
                if not .3<=wait<=12:
                    raise ValueError()
            except ValueError:
                self.status.set('Set a delay between 0.3 and 12 seconds.')
                return
            steps=self.layout.setdefault(ROUTES[self.group.get()],[])
            if len(steps)>=24:
                self.status.set('Use at most 24 clicks per path.')
                return
            self.pending.update(point=[x,y],action=self.action.get(),wait=wait)
            steps.append(self.pending)
            self.pending=None
            self.pic.create_oval(x-6,y-6,x+6,y+6,outline=GOLD,width=3)
            self.status.set('Step added. Perform it manually in game, then capture the next screen.')
            self.populate(0)
        else:
            self.drag=(x,y)

    def motion(self,e):
        if self.drag:
            self.pic.delete('drag')
            self.pic.create_rectangle(*self.drag,*self.xy(e),outline=GOLD,width=2,tags='drag')

    def end(self,e):
        if not self.drag:
            return
        a,b=self.drag
        self.drag=None
        x,y=self.xy(e)
        rect=[min(x,a),min(y,b),abs(x-a),abs(y-b)]
        self.pic.delete('drag')
        try:
            self.frame.crop(rect)
            if self.fields:
                i=self.box.curselection()[0]
                key=self.fields[i]
                if FIELDS[key][0]=='label':
                    v=self.frame.template(rect)
                    if not self.frame.matches(v):
                        raise Stop('Choose a higher contrast label.')
                else:
                    v={'box':rect}
                self.layout[key]=v
                self.status.set(FIELDS[key][1]+' mapped. Choose another field, or use Check selected field.')
                self.populate(i)
            else:
                self.pending=self.frame.template(rect)
                if not self.frame.matches(self.pending):
                    self.pending=None
                    raise Stop('Choose a higher contrast label.')
                self.status.set('Landmark captured. Now click the target on this same snapshot.')
        except Exception as error:
            self.status.set(str(error))
        self.draw()

    def remove(self):
        steps=self.layout.get(ROUTES[self.group.get()],[])
        if self.pending:
            self.pending=None
        elif steps:
            steps.pop()
        self.populate(0)

    def draw(self):
        self.pic.delete('outlines')
        if not self.frame:
            return
        chosen=self.box.curselection()
        for i,key in enumerate(self.fields):
            if key in self.layout:
                x,y,w,h=self.layout[key]['box']
                col=GOLD if chosen and chosen[0]==i else MINT
                self.pic.create_rectangle(x-1,y-1,x+w+1,y+h+1,outline=col,width=2,tags='outlines')
        if self.pending:
            x,y,w,h=self.pending['box']
            self.pic.create_rectangle(x,y,x+w,y+h,outline=GOLD,width=2,tags='outlines')

    def check(self):
        try:
            key=self.fields[self.box.curselection()[0]]
            if not self.frame or key not in self.layout:
                raise Stop('Capture this screen and drag a box around the field first.')
            field=self.layout[key]
            if 'ref' in field:
                self.status.set('Landmark matches this screen.' if self.frame.matches(field) else 'Landmark mismatch. Remap it.')
            else:
                im=self.frame.crop(field['box'])
                ocr=OCR()
                kind=FIELDS[key][0]
                a,b=[ocr.read(im,kind,i) for i in (0,1)]
                self.status.set(f'Both readings agree on {a}. Check against the game.' if a==b else
                                f'Conflicting readings {a} and {b}. Redraw this box.')
        except Exception as err:
            self.status.set(str(err))
