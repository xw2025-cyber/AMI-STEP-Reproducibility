import argparse, inspect, json, math, re, shutil, sys, threading, traceback, os

from pathlib import Path

from datetime import datetime

import numpy as np

import pandas as pd

from scipy.special import softmax

from threadpoolctl import threadpool_limits

def need(x,m):
 if not x:raise RuntimeError(m)

def era_masks(idx,margin):
 bounds=[]
 for a in idx.itertuples():
  q=re.fullmatch(r'\s*(\d{4})\s*[-–]\s*(\d{4})\s*',str(a.anchor_year_group));need(q,'anchor year range');shift=int(a.shifted_year)-int(a.anchor_year);bounds.append((int(q[1])+shift,int(q[2])+shift))
 bounds=np.asarray(bounds);subject=idx.subject_id.to_numpy();early=bounds[:,1]+margin<2017;late=bounds[:,0]-margin>=2017;shared=np.isin(subject,list(set(subject[early])&set(subject[late])));return early&~shared,late&~shared

