"""Data-free checks; not study model training or re-estimation."""
import importlib
import pathlib
import unittest
import numpy as np
from ami_step.trainer import outcomes,expand
from ami_step.en8_and_probability import prob
from ami_step.portable_prediction import portable_predict
from ami_step.candidate_ml import preprocess,transform
class Smoke(unittest.TestCase):
 def test_imports(self):
  for p in (pathlib.Path(__file__).resolve().parents[1]/'ami_step').glob('*.py'):
   importlib.import_module('ami_step.'+p.stem)
 def test_endpoints(self):
  y=outcomes(np.array([12.,48.,80.]),np.array([1,1,3]))
  np.testing.assert_array_equal(y[0],np.ones(7))
  np.testing.assert_array_equal(y[1],[0,1,1,1,1,1,1])
  np.testing.assert_array_equal(y[2],np.zeros(7))
  X=np.array([[1.],[2.],[3.]])
  a,b=expand(X,np.array([12.,48.,80.]),np.array([1,1,3]))
  self.assertEqual(a.shape,(7,7))
  self.assertEqual(b.tolist(),[1,0,1,0,0,0,3])
 def test_frozen_prediction_math(self):
  a=dict(lo=np.array([0.]),hi=np.array([10.]),median=np.array([5.]),mean=np.array([5.]),scale=np.array([1.]),classes=np.array([0,1,3]),coef=np.zeros((3,8)),intercept=np.zeros(3))
  X=np.array([[1.],[np.nan]])
  d,c,s=prob(X,a)
  np.testing.assert_allclose(d+c+s,1.)
  np.testing.assert_allclose(d[:,0],1/3)
  np.testing.assert_allclose(d,portable_predict(X,a))
  self.assertTrue(np.all(np.diff(d,axis=1)>=0))
 def test_preprocess(self):
  X=np.array([[1.,2.],[3.,np.nan],[4.,8.]])
  a=preprocess(X);z=transform(X,a)
  self.assertTrue(np.isfinite(z).all())
  np.testing.assert_array_equal(z[:,2:],np.isnan(X))
if __name__=='__main__':unittest.main()
