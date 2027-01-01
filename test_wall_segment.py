# Copyright 2027 Datum Check contributors. Apache-2.0.
"""Offline consistency checks for the condensed wall solver. No project data."""
from panels import cantilevers
import numpy as np

def validate():
    for n in (1,2,5,7):
        for joint in (0.,125.,800.):
            lengths=np.linspace(72.,128.,n)
            def calc(w,j=joint):
                return cantilevers(w,7.5,318.,5500.,j)
            k,s,m,a=calc(lengths)
            k2,s2,m2,a2=calc(lengths[::-1])
            assert np.isclose(k,k2)
            assert np.isclose(a.sum(),0)
            assert np.allclose(a,-a2[::-1])
            assert np.allclose(s,s2[::-1])
            assert np.allclose(m,m2[::-1])
            assert k>=calc(lengths,0.)[0]-1.e-8
            if not joint:
                independent=sum(calc([l])[0] for l in lengths)
                assert np.isclose(k,independent)
                assert np.allclose(a,0)
                assert np.isclose(m.sum(),318.)
    print('12 isolated and coupled wall segment tests passed')

if __name__=='__main__':validate()
