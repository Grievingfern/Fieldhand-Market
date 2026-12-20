"""Exercise the live reader on an offline board. The fake client never sends input."""
import base64
import json
from pathlib import Path
import random
import sys
import zlib

sys.path.insert(0,str(Path(__file__).resolve().parent/'tests'))
from test_screen import Client
from screen import Screen
from market import Trader, Rules, Ledger
from vision import Frame, OCR


class TestBoard(Client):
    def __init__(self):
        super().__init__()
        samples=(Path(__file__).resolve().parent/'tests'/'sample_labels.json')
        self.glyphs={k:zlib.decompress(base64.b64decode(v)) for k,v in
                     json.loads(samples.read_text(encoding='utf8')).items()}
        self.patterns={}
        for group in self.labels.values():
            for key in group:
                entry=self.mark(key)
                box=entry['box']
                w,h=box[2:]
                self.patterns[key]=pattern=random.Random(key).randbytes(w*h)
                entry['ref']=base64.b64encode(pattern).decode('ascii')

    def mark(self,key):
        if key in self.m:
            return self.m[key]
        return self.m['to_sale' if key=='goto' else 'to_home'][0]

    def frame(self):
        screen=bytearray([40])*(1100*800)
        def paste(rect,data):
            x,y,w,h=rect
            for i in range(h):
                pos=(y+i)*1100+x
                screen[pos:pos+w]=data[i*w:(i+1)*w]
        for box,value in self.pages[self.page].items():
            paste(box,self.glyphs[str(value)])
        for key in self.labels[self.page]:
            paste(self.mark(key)['box'],self.patterns[key])
        return Frame(1100,800,bytes(screen))


def check():
    print('Testing Tesseract with synthetic screens. No game input.')
    pc=TestBoard()
    rules=Rules(rows=1,passes=1,slots=1)
    db=Ledger(':memory:')
    try:
        ui=Screen(pc,pc.m,rules,print,False,OCR())
        Trader(ui,rules,db,lambda k,v:print(v) if k=='log' else None).run()
        if ((pc.page,pc.charged,pc.price,pc.orders)!=('HOME',25200,916,1)
                or db.all()[0]['status']!='LISTED'):
            raise RuntimeError('The local OCR test could not verify the entire cycle.')
        print('PASS. All simulated prompts matched. Check your own layout separately.')
    finally:
        db.close()


if __name__=='__main__':
    check()
