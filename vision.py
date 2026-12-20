"""Reference patches and local OCR. No cloud calls and no saved full screens."""
from __future__ import annotations
import base64
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
from dataclasses import dataclass
from market import Stop


class Unreadable(Stop):
    pass


def locate_ocr():
    for base in (os.environ.get('ProgramFiles'),os.environ.get('LOCALAPPDATA')):
        if base:
            for sub in ('Tesseract-OCR','Programs/Tesseract-OCR'):
                p=Path(base)/sub/'tesseract.exe'
                if p.is_file():
                    return str(p)
    return shutil.which('tesseract')


def numeric(value):
    s=value.strip()
    if not re.fullmatch(r'(?:[1-9][0-9]{0,8}|[1-9][0-9]{0,2}(?:,[0-9]{3}){1,2}|0)',s):
        raise Unreadable(f'Unclear gil or quantity reading ({s[:30]}).')
    return int(s.replace(',',''))


def item(value):
    name=' '.join(value.split())
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 '().&+\-]{1,79}",name) or len(re.findall('[A-Za-z]',name))<2:
        raise Unreadable('Unreadable English item name. Use plain materials.')
    return name


def center(rect):
    x,y,w,h=rect
    return x+w//2,y+h//2


def fit(rect,size):
    if len(rect)!=4 or not all(type(v) is int for v in rect):
        raise Stop('Invalid rectangle. Re-map this field.')
    x,y,w,h=rect
    if not (w>=4 and h>=4 and x>=0 and y>=0 and x+w<=size[0] and y+h<=size[1]):
        raise Stop('Mapped field is outside the game window.')


def offset(rect,dy):
    x,y,w,h=rect
    return [x,y+dy,w,h]


@dataclass(frozen=True)
class Frame:
    w: int
    h: int
    data: bytes

    def __post_init__(self):
        if self.w*self.h!=len(self.data) or min(self.w,self.h)<1:
            raise Stop('Invalid screen capture.')

    def crop(self,rect):
        fit(rect,(self.w,self.h))
        x,y,w,h=rect
        return Frame(w,h,b''.join(self.data[i:i+w] for i in
                     range(y*self.w+x,(y+h)*self.w+x,self.w)))

    def pgm(self):
        return f'P5\n{self.w} {self.h}\n255\n'.encode()+self.data

    def text_image(self, variant=0):
        # Normalize contrast and enlarge. Most game panels have light text.
        lo,hi=min(self.data),max(self.data)
        if hi-lo < 34:
            raise Unreadable('Blank or low-contrast field.')
        inverse=(sum(self.data)/len(self.data)) < (hi+lo)/2
        scale=(3,4,5,2)[variant]
        transform=[]
        for i in range(256):
            grey=max(0,min(255,(i-lo)*255//(hi-lo)))
            if inverse:
                grey=255-grey
            if variant==1:
                grey=max(0,min(255,(grey-12)*11//10))
            transform.append(bytes([grey])*scale)
        w=self.w*scale+32
        edge=bytes([255])*16
        blank=bytes([255])*w*12
        out=[blank]
        for start in range(0,len(self.data),self.w):
            line=b''.join(transform[v] for v in self.data[start:start+self.w])
            out.append((edge+line+edge)*scale)
        out.append(blank)
        return Frame(w,self.h*scale+24,b''.join(out)).pgm()

    def template(self,rect):
        p=self.crop(rect)
        if p.w*p.h>40000 or p.w<9 or p.h<7 or max(p.data)-min(p.data)<40:
            raise Stop('Drag a small tight box around distinctive lettering or an icon.')
        return {'box':list(rect),'ref':base64.b64encode(p.data).decode('ascii')}

    def matches(self,anchor):
        actual=self.crop(anchor['box']).data
        ref=base64.b64decode(anchor['ref'],validate=True)
        if len(actual)!=len(ref):
            return False
        n=len(ref)
        u,v=sum(actual),sum(ref)
        aa=n*sum(x*x for x in actual)-u*u
        bb=n*sum(x*x for x in ref)-v*v
        if min(aa,bb) < (n*8)**2:
            return False
        corr=(n*sum(a*b for a,b in zip(actual,ref))-u*v)/math.sqrt(aa*bb)
        return corr>=.91


class OCR:
    def __init__(self):
        self.exe=locate_ocr()
        if not self.exe:
            raise Stop('Install Tesseract with English data, then reopen the app.')

    def read(self,image,kind,variant=0):
        try:
            return self._one(image,kind,variant)
        except Unreadable as first:
            if 'confidence' not in str(first):
                raise
            # Try a different magnification. Never lower the threshold.
            return self._one(image,kind,variant+2)

    def _one(self,image,kind,variant):
        cmd=[self.exe,'stdin','stdout','-l','eng','--psm','7','--dpi','300','tsv']
        try:
            p=subprocess.run(cmd,input=image.text_image(variant),capture_output=True,timeout=4,
                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),
                env={**os.environ,'OMP_THREAD_LIMIT':'1'})
        except (OSError,subprocess.TimeoutExpired) as e:
            raise Stop('Local OCR failed or timed out.') from e
        if p.returncode:
            raise Stop('Check Tesseract installation and English language data.')
        words=[]
        for line in p.stdout.decode('utf-8',errors='replace').splitlines()[1:]:
            fields=line.split('\t')
            if len(fields)!=12 or fields[0]!='5' or not fields[-1].strip():
                continue
            if float(fields[10]) < (65 if kind=='number' else 55):
                raise Unreadable('OCR confidence too low. Zoom the game UI or remap this field.')
            words.append(fields[11].strip())
        if kind=='number':
            if len(words)!=1:
                raise Unreadable('Select only the number, excluding currency icons.')
            return numeric(words[0])
        return item(' '.join(words))
