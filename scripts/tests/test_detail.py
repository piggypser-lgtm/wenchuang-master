"""Checks joining the local alternatives to the regular slicing workflow."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import detail
import path_check
import slice_master


class LocalPlans(unittest.TestCase):
    def setUp(self):
        self.cfg = dict(initial_layer_print_height="0.2", layer_height="0.2",
                        min_layer_height=["0.08"], max_layer_height=["0.28"])

    def plan(self,*options):
        args = slice_master.parser().parse_args(["plan","A.stl","--out","plan.json",*options])
        request = {k:v for k,v in vars(args).items() if k not in ("inputs","out")}
        plan = dict(request=request,kind="stl",inputs=[dict(file="A.stl",chosen=dict(size_mm=[1,2,117]))])
        data = detail.plan_detail(plan,self.cfg,None,[])
        self.assertEqual(data,json.loads(json.dumps(data)))
        return data

    def test_combined_and_no_change(self):
        self.assertIsNone(self.plan())
        data=self.plan("--layer-band","90:117:0.12","--layer-band","0:25:0.16",
                       "--seam","paint","--seam-angle","45")
        self.assertEqual(data["seam"],dict(mode="paint",angle=45,width=6))
        self.assertEqual(data["layers"]["bands"],[[0,25,.16],[90,117,.12]])
        self.assertEqual(data["layers"]["initial_height"],.2)

    def test_malformed_or_conflicting(self):
        for spec in ("10:117:.06","10:117:.29","0:11:inf","-1:3:.1","1:118:.16",
                     "1:5:0.2","1:2","1:2:NaN","50:50:.12"):
            with self.subTest(spec=spec),self.assertRaises(ValueError):
                self.plan("--layer-band="+spec)
        for spec in ("--layer-band 1:4:.12 --layer-band 3:6:.16","--seam paint",
                     "--seam paint --seam-angle inf","--seam back --seam-width 8",
                     "--seam-angle 15","--object-id 2","--object-id 2 --seam back",
                     "--goal speed --seam back"):
            with self.subTest(spec=spec),self.assertRaises(ValueError):
                self.plan(*spec.split())

    def test_nozzle_intersection_and_first_layer(self):
        self.cfg.update(max_layer_height=["0.28","0.22"])
        with self.assertRaises(ValueError):
            self.plan("--layer-band","20:30:.24")
        self.cfg.update(initial_layer_print_height=".26")
        with self.assertRaises(ValueError):
            self.plan("--layer-band","20:30:.16")

    def test_target_by_plate_and_object(self):
        info={"plates":[dict(id="2",instances=[dict(object_id=str(i),identify_id=str(i+10)) for i in (3,5)])],
              "objects":[dict(id=str(i),instances=[{}],name="same") for i in (3,5)]}
        for plates,oid in [([1],3),([2],None),([2],7)]:
            with self.assertRaises(ValueError):
                detail._target(info,plates,oid)
        target,_=detail._target(info,[2],5)
        self.assertEqual(target,dict(object_id=5,plate=2,label_id=15,name="same"))
        info["plates"][0]["instances"][1]["identify_id"]="13"
        with self.assertRaises(ValueError):
            detail._target(info,[2],5)


class PathEvidence(unittest.TestCase):
    def test_object_filter_and_support_only(self):
        code=b"""G90
M83
; Z_HEIGHT: 0.2
; OBJECT_ID: 18
G0 X30 Y20
; FEATURE: Outer wall
G1 X21 E0.03
; OBJECT_ID: 17
G0 X101 Y120
; FEATURE: Outer wall
G1 F1000
G1 E.8
G2 X100 Y120 I-1 J0 E.02
; Z_HEIGHT: 0.25
; OBJECT_ID: 17
; FEATURE: Support
G1 X101 Y103 E.05
; Z_HEIGHT: 0.32
; OBJECT_ID: 17
; FEATURE: Outer wall
G1 X104 E.2
"""
        points=path_check.outer_starts(code.splitlines(),17)
        self.assertEqual(points,{.2:(101,120), .32:(101,103)})
        with self.assertRaises(ValueError):
            path_check.outer_starts(code.splitlines(),99)
        with self.assertRaises(ValueError):
            path_check.outer_starts(code.replace(b"M83",b"M82").splitlines(),17)

    def test_seam_zero_hits_and_offset_plates(self):
        sample={.2:(100,90),.4:(101,90)}
        for mode in ("back","paint"):
            changes=dict(target=dict(plate=1),seam=dict(mode=mode,angle=45,width=6,
                         center_xy=[100,100],painted_faces=12))
            with self.assertRaises(ValueError):
                path_check.measure(sample,changes)
            changes["target"]["plate"]=2
            result=path_check.measure(sample,changes)
            self.assertTrue(result["direction_review_needed"])
            self.assertNotIn("rear",result)

    def test_no_match_or_interior_mismatch(self):
        changes=dict(target=dict(plate=1),layers=dict(initial_height=.20,bands=[[0,1.0,.12]]))
        for heights in [[.2,.4,.6,.8,1],[.2,.32,.52,.72,.92]]:
            with self.assertRaises(ValueError):
                path_check.measure(dict.fromkeys(heights,(2,2)),changes)
        result=path_check.measure(dict.fromkeys([.2,.32,.44,.56],(2,2)),changes)
        self.assertEqual(result["bands"][0]["matched"],3)
