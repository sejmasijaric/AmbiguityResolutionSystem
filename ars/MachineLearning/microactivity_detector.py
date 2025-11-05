"""
microactivity_detector.py
-----------------------------------------------------------
YOLOv11-based Microactivity Detection (Integration-Ready)
Compatible with Sejma Sijaric’s Ambiguity Resolution System

Performs fine-grained detection of microactivities using YOLOv11 segmentation.
Applies mask–box fusion, temporal persistence for disinfectant wipe, and
a 5-frame aggregation window to provide stable activity predictions.

Microactivities:
 - Injection
 - Tourniquet
 - Disinfection

Output format (Sejma-compatible):
{
    "activity": "Injection",
    "confidence": 0.82
}

Author: Raúl Jiménez Cruz
-----------------------------------------------------------
"""

import os
import cv2
import numpy as np
import pandas as pd
import logging
import threading
from collections import deque, Counter
from ultralytics import YOLO


class MicroactivityDetector:
    def __init__(self, model_path=None, debug=False, window_size=5):
        """
        Initialize YOLOv11 segmentation model for microactivity detection.
        :param model_path: Path to the trained best.pt segmentation model.
        :param debug: If True, saves CSVs for analysis.
        :param window_size: Number of frames for aggregation (default = 5).
        """
        if model_path is None:
            # --- Sejma integration-safe path ---
            model_path = os.path.join(os.path.dirname(__file__), "YOLO-model/best.pt")

        self.model_path = os.path.abspath(model_path)
        self.debug = debug
        self.window_size = window_size
        self.lock = threading.Lock()  # --- Sejma integration-safe concurrency guard ---

        # Load YOLOv11 model
        self.model = YOLO(self.model_path)
        logging.info(f"[INFO] YOLOv11 model loaded from: {self.model_path}")

        # Canonical name mapping
        self.NAME_SYNONYMS = {
            "syringe": ["white and blue syringe", "syringe", "blue-white syringe"],
            "gloves": ["white gloves", "gloves"],
            "training arm": ["orange arm", "training arm", "arm"],
            "rubber band": ["yellow rubber band", "rubber band", "tourniquet"],
            "disinfectant wipe": [
                "disinfectant wipe", "white wipe", "wipe", "sponge",
                "gauze", "cotton", "cotton pad", "alcohol pad",
                "swab", "swab pad", "pad", "towel"
            ]
        }

        self.raw2canon = {s.lower(): canon for canon, syns in self.NAME_SYNONYMS.items() for s in syns}
        self.OBJECTS = list(self.NAME_SYNONYMS.keys())

        # Frame buffer for temporal aggregation
        self.activity_buffer = deque(maxlen=self.window_size)

        # Temporal persistence for disinfectant wipe
        self.PERSIST_WIPE = 8
        self.wipe_last_seen = -999
        self.wipe_buffer = None
        self.frame_id = 0

        # Optional debugging
        self.debug_records = []

    # ==========================================================
    # Helper functions
    # ==========================================================
    def compute_iou(self, a, b):
        xA, yA = max(a[0], b[0]), max(a[1], b[1])
        xB, yB = min(a[2], b[2]), min(a[3], b[3])
        inter = max(0, xB - xA) * max(0, yB - yA)
        if inter <= 0:
            return 0.0
        areaA = (a[2] - a[0]) * (a[3] - a[1])
        areaB = (b[2] - b[0]) * (b[3] - b[1])
        return inter / float(areaA + areaB - inter + 1e-6)

    def bbox_center(self, b):
        return ((b[0] + b[2]) * 0.5, (b[1] + b[3]) * 0.5)

    def fused_iou(self, mask_a, mask_b, box_a, box_b, alpha=0.7):
        if mask_a is None or mask_b is None:
            iou_mask = 0.0
        else:
            inter = cv2.bitwise_and(mask_a, mask_b)
            inter_area = np.count_nonzero(inter)
            if inter_area == 0:
                iou_mask = 0.0
            else:
                union_area = np.count_nonzero(mask_a) + np.count_nonzero(mask_b) - inter_area
                iou_mask = inter_area / float(union_area + 1e-6)
        iou_box = self.compute_iou(box_a, box_b)
        return alpha * iou_mask + (1 - alpha) * iou_box

    def avg_contact_fused(self, glove_mask, glove_box, obj_masks, obj_boxes, img_diag):
        if glove_mask is None or glove_box is None or len(obj_masks) == 0:
            return 0.0, 1.0
        ious, dists = [], []
        g_cx, g_cy = self.bbox_center(glove_box)
        for m, b in zip(obj_masks, obj_boxes):
            iou = self.fused_iou(glove_mask, m, glove_box, b)
            bx, by = self.bbox_center(b)
            d = ((g_cx - bx) ** 2 + (g_cy - by) ** 2) ** 0.5 / (img_diag + 1e-6)
            ious.append(iou)
            dists.append(d)
        return np.mean(ious), np.min(dists)

    # ==========================================================
    # Main inference function
    # ==========================================================
    def infer_frame(self, frame):
        """Perform microactivity inference on a single frame."""
        with self.lock:  # --- Sejma integration-safe threading guard ---
            self.frame_id += 1
            H, W, _ = frame.shape
            img_diag = (W ** 2 + H ** 2) ** 0.5

            res = self.model(frame, conf=0.25, iou=0.55, imgsz=640, verbose=False)[0]
            if not hasattr(res, "masks") or res.masks is None:
                return {"activity": "No detection", "confidence": 0.0}

            cls_ids = res.boxes.cls.cpu().numpy().astype(int)
            boxes = res.boxes.xyxy.cpu().numpy()
            masks = res.masks.data.cpu().numpy()
            names = [self.model.names[i].lower() for i in cls_ids]

            # Group masks and boxes by canonical class name
            mask_by_class, box_by_class = {}, {}
            for cname, m, b in zip(names, masks, boxes):
                cname = self.raw2canon.get(cname, cname)
                if cname not in mask_by_class:
                    mask_by_class[cname], box_by_class[cname] = [], []
                mask_by_class[cname].append((m > 0.5).astype(np.uint8) * 255)
                box_by_class[cname].append(b)

            # Key objects
            GLOVES = mask_by_class.get("gloves", [])
            ARM = mask_by_class.get("training arm", [])
            SYR = mask_by_class.get("syringe", [])
            RUBBER = mask_by_class.get("rubber band", [])
            WIPE = mask_by_class.get("disinfectant wipe", [])

            GBOXES = box_by_class.get("gloves", [])
            ABXES = box_by_class.get("training arm", [])
            SBXES = box_by_class.get("syringe", [])
            RBXES = box_by_class.get("rubber band", [])
            WBXES = box_by_class.get("disinfectant wipe", [])

            # --- Wipe temporal persistence ---
            if len(WIPE) > 0:
                self.wipe_last_seen = self.frame_id
                self.wipe_buffer = (WIPE, WBXES)
            elif self.frame_id - self.wipe_last_seen <= self.PERSIST_WIPE and self.wipe_buffer:
                WIPE, WBXES = self.wipe_buffer

            # --- Merge gloves ---
            glove_mask, glove_box = None, None
            if len(GLOVES) >= 2 and len(GBOXES) >= 2:
                glove_mask = cv2.bitwise_or(GLOVES[0], GLOVES[1])
                x1 = min(GBOXES[0][0], GBOXES[1][0])
                y1 = min(GBOXES[0][1], GBOXES[1][1])
                x2 = max(GBOXES[0][2], GBOXES[1][2])
                y2 = max(GBOXES[0][3], GBOXES[1][3])
                glove_box = [x1, y1, x2, y2]

            # --- Compute interactions ---
            iou_syr, d_syr = self.avg_contact_fused(glove_mask, glove_box, SYR, SBXES, img_diag)
            iou_rub, d_rub = self.avg_contact_fused(glove_mask, glove_box, RUBBER, RBXES, img_diag)
            iou_wip, d_wip = self.avg_contact_fused(glove_mask, glove_box, WIPE, WBXES, img_diag)
            iou_arm, d_arm = self.avg_contact_fused(glove_mask, glove_box, ARM, ABXES, img_diag)

            # --- Clinical rule-based inference ---
            activity = "No clear activity"
            #touching_syr  = (iou_syr > 0.05) or (d_syr < 0.12)
            #touching_rub  = (iou_rub > 0.05) or (d_rub < 0.12)
            #touching_wipe = (iou_wip > 0.03) or (d_wip < 0.18)
            
            if len(GLOVES) >= 2 and len(ARM) > 0 and len(SYR) > 0 and (iou_syr > 0.05 or d_syr < 0.12):
                activity = "Injection"
            elif len(GLOVES) >= 2 and len(ARM) > 0 and (iou_rub > 0.05 or d_rub < 0.12) and len(SYR) == 0:
                activity = "Tourniquet"
            elif len(GLOVES) >= 2 and len(ARM) > 0 and not SYR and (len(WIPE) > 0 or iou_arm > 0.01):
                activity = "Disinfection"

            # --- Confidence aggregation (average over involved objects) ---
            conf_map = res.boxes.conf.cpu().numpy()
            conf_activity = 0.0
            if activity == "Injection":
                conf_activity = np.mean([
                    np.mean(conf_map[np.where(np.array(names) == "gloves")]) if "gloves" in names else 0,
                    np.mean(conf_map[np.where(np.array(names) == "training arm")]) if "training arm" in names else 0,
                    np.mean(conf_map[np.where(np.array(names) == "syringe")]) if "syringe" in names else 0
                ])
            elif activity == "Tourniquet":
                conf_activity = np.mean([
                    np.mean(conf_map[np.where(np.array(names) == "gloves")]) if "gloves" in names else 0,
                    np.mean(conf_map[np.where(np.array(names) == "training arm")]) if "training arm" in names else 0,
                    np.mean(conf_map[np.where(np.array(names) == "rubber band")]) if "rubber band" in names else 0
                ])
            elif activity == "Disinfection":
                conf_activity = np.mean([
                    np.mean(conf_map[np.where(np.array(names) == "gloves")]) if "gloves" in names else 0,
                    np.mean(conf_map[np.where(np.array(names) == "training arm")]) if "training arm" in names else 0,
                    np.mean(conf_map[np.where(np.array(names) == "disinfectant wipe")]) if "disinfectant wipe" in names else 0
                ])

            # --- Temporal averaging (5-frame window) ---
            self.activity_buffer.append((activity, conf_activity))
            if len(self.activity_buffer) == self.window_size:
                acts, confs = zip(*self.activity_buffer)
                counts = Counter(acts)
                main_act, _ = counts.most_common(1)[0]
                mean_conf = np.mean([c for a, c in self.activity_buffer if a == main_act])
                confidence = round(mean_conf, 2)
            else:
                main_act, confidence = activity, round(conf_activity, 2)

            # --- Debug record ---
            if self.debug:
                self.debug_records.append({
                    "frame_id": self.frame_id,
                    "activity": activity,
                    "smoothed_activity": main_act,
                    "confidence": confidence,
                    "iou_syr": iou_syr,
                    "iou_rub": iou_rub,
                    "iou_wip": iou_wip,
                    "iou_arm": iou_arm
                })

            return {"activity": str(main_act), "confidence": float(confidence)}

    # ==========================================================
    # Debug utilities
    # ==========================================================
    def save_debug_csv(self, output_path="microactivity_debug.csv"):
        if not self.debug or not self.debug_records:
            logging.info("[INFO] Debug mode inactive or no records to save.")
            return
        pd.DataFrame(self.debug_records).to_csv(output_path, index=False)
        logging.info(f"[DEBUG] CSV saved at: {output_path}")


# Local test mode (standalone)
if __name__ == "__main__":
    video_path = os.path.join(os.path.dirname(__file__), "../../test_videos/sample.mp4")
    model_path = os.path.join(os.path.dirname(__file__), "YOLO-model/best.pt")

    detector = MicroactivityDetector(model_path, debug=True)
    cap = cv2.VideoCapture(video_path)

    while True:
        ok, frame = cap.read()
        if not ok:
            break
        result = detector.infer_frame(frame)
        print(f"[Frame {detector.frame_id}] Activity={result['activity']} (Conf={result['confidence']})")

    cap.release()
    detector.save_debug_csv()
