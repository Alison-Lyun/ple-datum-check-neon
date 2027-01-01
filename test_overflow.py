# Copyright 2027 Datum Check contributors. Apache-2.0.
"""Offline tests of vertical intervals. No project files needed."""
from overflow import D,gaps
from itertools import permutations
def main():
    for base in ['0.00','2350.17','-25.09']:
        z=D(base)
        w,c,b=z,z+D('0.41'),z+D('1.28')
        assert gaps(w,c,b)==(D('0.41'),D('0.87'),D('1.28'))
        for order in permutations([w,c,b]):
            if order==(w,c,b):continue
            try:gaps(*order)
            except ValueError:continue
            raise AssertionError('inverted control levels were accepted')
    print('three offsets and fifteen inverted sections checked')
if __name__=='__main__':main()
