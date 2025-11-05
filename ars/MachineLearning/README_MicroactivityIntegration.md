# YOLOv11 Microactivity Detection Integration  
This document contains all steps required to integrate Raúl’s YOLOv11 segmentation-based microactivity detector into your Ambiguity Resolution System. No Orchestrator or Publisher modifications are needed.

---
## Table of Contents
- [Overview](#overview)
- [Prerequisites](#prerequisites)
- [Folder Structure](#folder-structure)
- [Integration with the Orchestrator](#integration-with-the-orchestrator)
- [Integration Edits Required in ml_inference.py](#integration-edits-required-in-mlinferencepy)
- [Switching Between Models](#switching-between-models)
- [Confidence Calculation](#confidence-calculation)
- [Installation](#installation)
- [Algorithmic Details](#algorithmic-details)
- [Local Testing (Standalone)](#local-testing-standalone)
- [Quick Validation After Integration](#quick-validation-after-integration)
- [Requirements](#requirements)
- [Maintenance Notes](#maintenance-notes)
- [Contributors](#contributors)
- [License](#license)
---

## Overview
This module enhances Sejma’s Ambiguity Resolution System by introducing **Raúl Jiménez’s YOLOv11-based microactivity detector**, which performs **segmentation-based recognition of phlebotomy activities** (Injection, Tourniquet, Disinfection).  
It is designed for **real-time use**, fully compatible with Sejma’s Orchestrator, and outputs the same JSON format:
```json
{
  "activity": "Injection",
  "confidence": 0.85
}
```
This ensures the module can replace or coexist with Sejma’s YOLOv11n classifier without any downstream code changes.

This module enables frame-level reasoning and real-time microactivity analysis while aligning its output schema with Sejma’s model interface for seamless interchangeability.

Both models share the same output schema, enabling drop-in replacement or comparative testing during deployment.
---
## Prerequisites
- **Python ≥ 3.10**  
- **YOLOv11 segmentation model (`best.pt`)** trained on the medical dataset (gloves, syringe, arm, rubber band, wipe).  
- Dependencies listed in `requirements_microactivity.txt`.

---
## Folder Structure
```text
AmbiguityResolutionSystem-main/
│
├── YOLO-model/
│   └── best.pt
│
├── test_videos/
│   └── sample.mp4
│
└── AmbiguityResolvementSystem/
    ├── MachineLearning/
    │   ├── microactivity_detector.py
    │   ├── ml_inference.py
    │   └── requirements_microactivity.txt
    ├── Orchestrator/
    ├── Publisher/
    └── CameraControl/
```
Ensure that `YOLO-model/best.pt` exists and paths are correct relative to `MachineLearning/`.

---
## Integration with the Orchestrator
The Orchestrator triggers the ML inference whenever ambiguity is detected.  
This detector integrates seamlessly by modifying the **ML inference stage**, without touching the Orchestrator or Publisher.

Typical flow:  
**[CameraControl] → [Orchestrator] → [MLManager → MicroactivityDetector] → [Publisher/UI]**

To integrate:
1. Open `AmbiguityResolvementSystem/MachineLearning/ml_inference.py`.
2. Import the detector:
   ```python
   from microactivity_detector import MicroactivityDetector
   ```
3. Initialize the model (at the top of the file):
   ```python
   detector = MicroactivityDetector(model_path='../../YOLO-model/best.pt')
   ```
4. Replace or extend the classifier call inside `model_inference()`:
   ```python
   result = detector.infer_frame(frame)
   print(f"[Microactivity] {result['activity']} (Conf: {result['confidence']})")
   return result
   ```

No modification to the Orchestrator is required — it will automatically use this logic when ambiguity arises.

*Note:*  Ensure that microactivity_detector.py is placed in the same MachineLearning/ directory as ml_inference.py before running the integration test.

---
## Integration Edits Required in ml_inference.py
To correctly integrate Raúl’s YOLOv11 segmentation-based microactivity detector within Sejma’s system, apply the following changes inside:
`AmbiguityResolvementSystem/MachineLearning/ml_inference.py`
#### Step 1. Import the Detector
Add this import line at the top of the file:
```python
from microactivity_detector import MicroactivityDetector
```
#### Step 2. Initialize the Detector
Below the imports, before any function definitions:
```python
# Initialize Raúl’s YOLOv11 segmentation model
detector = MicroactivityDetector(model_path='../../YOLO-model/best.pt', debug=False)
```
#### Step 3. Modify the model_inference() Function
Edit or extend the existing function as follows:
```python
def model_inference(frame_paths, use_raul=False):
    """
    Unified inference function allowing to switch between Sejma’s and Raúl’s models.
    """

    if use_raul:
        # Run Raúl's YOLOv11 segmentation-based microactivity detector
        if not frame_paths:
            return {"error": "No image found!"}
        print("[INFO] Using Raúl’s YOLOv11 segmentation model...")
        frame = cv2.imread(frame_paths[0])
        if frame is None:
            return {"error": "Could not read frame"}
        result = detector.infer_frame(frame)
        return result

    else:
        # Default behavior — Sejma’s YOLOv11n classification model
        if not frame_paths:
            return {"error": "No image found!"}
        print("[INFO] Using Sejma’s YOLOv11n classification model...")
        result = model(frame_paths)
        formatted_result = format_model_output(result, frame_paths)
        return formatted_result
```
#### Step 4. Output Format
Both models return identical JSON outputs:
```json
{
  "activity": "Injection",
  "confidence": 0.85
}
```
#### Step 5. Test the Integration
After saving the file:
```bash
cd AmbiguityResolvementSystem/MachineLearning
python ml_inference.py
```
Then, to run Raúl’s detector manually:
```python
result = model_inference(["../../test_videos/sample_frame.jpg"], use_raul=True)
print(result)
```
Expected output:
```txt
[INFO] Using Raúl’s YOLOv11 segmentation model
[Frame 47] Activity=Tourniquet (Conf=0.78)
```
After running, both models (Sejma’s and Raúl’s) will return equivalent outputs in the same format, allowing direct comparison during testing.
Once saved, the Orchestrator will automatically use this inference logic when ambiguity is detected.

---
## Switching Between Models
Both Sejma’s **YOLOv11n classification model** and Raúl’s **YOLOv11 segmentation-based detector** can now coexist.

### How to Select the Model
Open:
```
AmbiguityResolvementSystem/MachineLearning/ml_inference.py
```

Use the following call to switch models dynamically:
```python
result = model_inference(frame_paths, use_raul=True)
```

- `use_raul=False` → Runs Sejma’s YOLOv11n classification model (default).  
- `use_raul=True` → Runs Raúl’s YOLOv11 segmentation-based detector.

This allows direct performance comparison between both models without modifying other components.

### Output Compatibility
Both models return identical JSON outputs:
```json
{
  "activity": "Injection",
  "confidence": 0.85
}
```
No changes are needed in the Orchestrator, Publisher, or UI.

---
## Confidence Calculation
The model computes confidence as a combination of **YOLO object detection certainty** and **temporal frame consistency** over a 5-frame rolling window.

| Activity | Objects Used for Confidence |
|-----------|-----------------------------|
| Injection | Gloves, Arm, Syringe |
| Tourniquet | Gloves, Arm, Rubber Band |
| Disinfection | Gloves, Arm, Wipe |

**Confidence formula:**
```text
confidence = (1/N) * Σ (mean YOLO object confidence per frame)
```
where \( N = 5 \) frames.  
```txt
Example Output:
[INFO] Using Raúl’s YOLOv11 segmentation model
[Frame 47] Activity=Tourniquet (Conf=0.78)
Injection → Confidence = 0.84
```
This ensures that higher-confidence detections produce stronger activity confidence.
This confidence value is dynamically computed as the mean of the object confidence scores involved in the activity, averaged across a 5-frame window.

---
## Installation
```bash
cd AmbiguityResolutionSystem-main
pip install -r requirements_microactivity.txt
```
Ensure your model file is located at:
```
AmbiguityResolutionSystem-main/YOLO-model/best.pt
```

---
## Algorithmic Details
1. **YOLOv11 Segmentation:** Detects objects per frame.  
2. **Mask–Box Fusion:** Combines pixel and box IoU for stable contact detection.  
3. **Temporal Persistence:** Keeps the disinfectant wipe active for 8 frames.  
4. **5-Frame Aggregation:** Determines dominant microactivity and averaged confidence.  
5. **Clinical Rules:**
   - Injection → gloves + arm + syringe  
   - Tourniquet → gloves + arm + rubber band (no syringe)  
   - Disinfection → gloves + arm + wipe (no syringe)

---
## Local Testing (Standalone)
Run standalone test before integration:
```bash
cd AmbiguityResolvementSystem/MachineLearning
python microactivity_detector.py
```
Expected output:
```txt
[Frame 1] Activity=No clear activity (Conf=0.00)
[Frame 12] Activity=Disinfection (Conf=0.80)
[Frame 20] Activity=Injection (Conf=1.00)
```

---
## Quick Validation After Integration
After connecting with Sejma’s Orchestrator:
```bash
python -m AmbiguityResolvementSystem.MachineLearning.microactivity_detector
```
This command can be executed directly on the system where the Orchestrator is deployed.
If you see real-time activity labels with confidence values, the integration was successful.
```txt
[INFO] Using Raúl’s YOLOv11 segmentation model
[Frame 47] Activity=Tourniquet (Conf=0.78)
```
---
## Requirements
```txt
ultralytics==8.3.110
opencv-python>=4.7
numpy>=1.24
pandas>=2.0
matplotlib>=3.7
tqdm>=4.65
```
Uninstall any existing `ultralytics` version before installing these dependencies.

---
## Maintenance Notes
- Real-time frame-level inference.  
- Optional CSV export (debug mode only).  
- Fully compatible with Sejma’s Orchestrator and Publisher.  
- Supports CPU and GPU inference automatically.

---
## Contributors
- **Raúl Jiménez Cruz** — Computer Vision Lead  
- **Sejma Sijarić** — System Architect  
- **César Torres Huitzil** — Integration Supervisor  

---
## License
Distributed for **academic and research purposes only**.  
© 2025 Raúl Jiménez Cruz, César Torres Huitzil & Sejma Sijarić.