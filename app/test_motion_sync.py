"""Synthetic keypoints and frame maps only. Never needs a user video."""
from fractions import Fraction
from pathlib import Path
import math
import tempfile
import unittest

import motion_sync as motion


def pose(frame):
    # A crouch and two differently timed hand movements.
    wrist=.24*math.exp(-((frame-29)/6)**2)
    reach=.25*math.exp(-((frame-67)/7)**2)
    stance=.12*math.exp(-((frame-54)/8)**2)
    points=[(.4,.28),(.6,.28),(.33,.43-wrist/2),(.67,.43-reach/2),
            (.28,.58-wrist),(.72,.58-reach),(.44,.54),(.56,.54),
            (.43-stance,.72),(.57+stance,.72),(.41-stance,.91),(.59+stance,.91),
            (.5,.28),(.5,.54),(.5,.14)]
    return ",".join(str(value) for x,y in points for value in (round(x*10000),round(y*10000),950))


def samples(count,shift=0):
    return ["0|"+pose(i+shift)+"|"+pose(i) for i in range(count)]


class MotionTests(unittest.TestCase):
    def test_identity_and_short_clips(self):
        for n in (1,9,34,96):
            self.assertEqual(motion.timeline(samples(n),n,1,24),list(range(n)))
        self.assertEqual(motion.timeline(["0||"]*45,45,1,24),list(range(45)))
        self.assertEqual(motion.timeline(["0|"+pose(0)+"|"+pose(29)]*96,96,1,24),list(range(96)))

    def test_timing_reversals_reduce_pose_error(self):
        rows=samples(48,5)+samples(96,-4)[48:]
        pos=motion.timeline(rows,96,1,24)
        self.assertAlmostEqual(pos[29],24,delta=1.5)
        self.assertAlmostEqual(pos[67],71,delta=1.5)
        self.assertEqual((pos[0],pos[-1]),(0,95))
        for x,y in zip(pos,pos[1:]):
            self.assertTrue(.4999<=y-x<=2.0001)
        self.assertLessEqual(max(abs(p-i) for i,p in enumerate(pos)),22)

    def test_cut_and_endcard(self):
        rows=samples(96,5)
        rows[31]="1"+rows[31][1:]
        rows[74:]=["0|"+pose(10)+"|"]*22
        path=motion.timeline(rows,96,1,24)
        for i in [0,30,31,73,*range(74,96)]:self.assertEqual(path[i],i)
        self.assertEqual(motion.timeline(["0||"]*18,53,3,60),list(range(53)))
        with self.assertRaisesRegex(ValueError,"采样帧数"):
            motion.timeline(rows,97,1,24)

    def test_no_jump_across_a_gap(self):
        rows=samples(96,-4)
        rows[20:26]=["0||"]*6
        rows[65]="0||"
        pos=motion.timeline(rows,96,1,24)
        self.assertEqual(pos[19:27],list(range(19,27)))
        self.assertAlmostEqual(pos[67],71,delta=2)

    def test_map_pts_and_rational_timebase(self):
        with tempfile.TemporaryDirectory() as d:
            rate=Fraction(24000,1001)
            filt,info=motion.map_filter([0.,.5,1.,3.],rate,True,Path(d))
            self.assertEqual((Path(d)/"motion.map").read_text().splitlines(),
                ["0 0 1001/24000","1 1 1001/24000","2 2 1001/24000","6 3 1001/24000"])
            self.assertIn("minterpolate=fps=48000/1001",filt)
            self.assertEqual(info["adjusted_frames"],2)
            self.assertTrue(info["smooth"])
            self.assertEqual(motion.map_filter([0.,1.,2.],rate,False,Path(d))[0],"")
