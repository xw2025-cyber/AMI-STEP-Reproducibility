import argparse, csv, datetime as dt, hashlib, io, json, math, os, re, shutil, subprocess, sys, zipfile

from collections import Counter, defaultdict

from decimal import Decimal

from pathlib import Path

from statistics import median

N=5696

DEATHS=175

def num(x):
    try:
        v=float(str(x).strip().rstrip('%'))
        return v if math.isfinite(v) else None
    except (ValueError,TypeError):return None

def b(x):return str(x).strip().lower() in ('true','t','yes','y','1','1.0')

def key(x):
    s=str(x or '').strip()
    if not s or s.lower() in ('nan','none','null','na'):return ''
    try:
        d=Decimal(s)
        if d.is_finite() and d==d.to_integral_value():return str(int(d))
    except Exception:pass
    return s

def time(x):
    try:
        v=dt.datetime.fromisoformat(str(x).strip().replace('Z','+00:00'))
        return v.astimezone(dt.timezone.utc).replace(tzinfo=None) if v.tzinfo else v
    except (ValueError,TypeError):return None

def q(v,a):
    s=sorted(v); i=(len(s)-1)*a; j=int(i)
    return s[j]+(s[min(j+1,len(s)-1)]-s[j])*(i-j)

def stat(v):
    v=[x for x in v if x is not None]
    return ({'n':len(v),'median':median(v),'q1':q(v,.25),'q3':q(v,.75),'min':min(v),'max':max(v)}
            if v else {'n':0})

def compatible(a,z,tol=0.005):
    return a is not None and z is not None and abs(a-z)<=tol

def datediff_hours(a,z):return (a-z).total_seconds()/3600

def pct(n,d):return round(100*n/d,1) if d else None

