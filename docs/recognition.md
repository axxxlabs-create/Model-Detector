# Face and object recognition

Image Detector runs optional inference locally. The base crawler and gallery do not
require OpenCV. The Analysis page reports separate runtime, face detector, face
matching and object detector readiness. Missing models are shown as **unavailable**;
an empty detection list alone is never evidence that inference succeeded.

## Install models

Run inside the installed application using its Python environment:

```bash
python -m imagedetector.model_assets install --data-dir "$HOME/.local/share/image-detector"
python -m imagedetector.model_assets check --data-dir "$HOME/.local/share/image-detector"
```

Use `--models yunet sface` to install only face recognition, or `--models yolox`
for object detection. Set the same data directory used by the server. The installer
stores the verified paths in application settings. Custom compatible paths can be
entered in Analysis settings. Restart the app after installing the OpenCV runtime;
changing a model path does not require restart.

The installer first tries the official OpenCV GitHub model mirror, then the official
OpenCV Hugging Face repository. Each completed file must have exactly the pinned
size and SHA-256 digest before it replaces a previous model. HTML pages, Git LFS
pointers, incomplete files and incorrect model revisions fail verification. Models
are not bundled in the application ZIP.

| Engine | Asset | Bytes | Purpose |
| --- | --- | ---: | --- |
| YuNet | face_detection_yunet_2023mar.onnx | 232,589 | Face boxes and five alignment landmarks |
| SFace | face_recognition_sface_2021dec.onnx | 38,696,353 | Face similarity against enrolled references |
| YOLOX-S | object_detection_yolox_2022nov.onnx | 35,858,002 | Boxes for 80 COCO object categories |

Combined weight download: **74,786,944 bytes**, approximately 71.3 MiB. Runtime
libraries require additional storage. The model family and filename are part of
the input contract: an arbitrary ONNX classifier or another YOLO export is not a
drop-in replacement.

## Runtime on Termux and Ubuntu

Use Termux's native OpenCV and NumPy packages where available; many desktop Linux
PyPI wheels do not target Android. A virtual environment must have access to system
packages if those packages were installed with `pkg`. On Ubuntu, a compatible
`opencv-python-headless` and NumPy installation is sufficient. The app uses CPU
inference with one OpenCV thread and serializes each Analyzer's network operations.

The pinned 2023 YuNet model expects a 320×320 input. The adapter preserves aspect
ratio, pads the image, runs the fixed input, and maps boxes and landmarks back to
the original image. This also avoids the fixed-versus-dynamic input mismatch in
the OpenCV 5.x ONNX engine. Small faces in large group photos can be missed because
of this resize; higher-resolution tiled face detection is not implemented.

YOLOX-S uses a 640×640 RGB input padded with 114, float32 values in the original
0–255 range, the raw 8/16/32-stride output heads, objectness × class probability,
and class-specific non-maximum suppression. The default object threshold is 0.40.
Detected labels are indexed for search independently of manual tags.

## Enroll and review faces

1. Create a person/model record and record consent for reference matching.
2. Import or collect a reference photo, analyze it and choose the correct face.
3. Enroll that face as a reference for the model. Group photos support a face index.
4. Manual enrollment schedules a scan of the model collection. New collected/imported images are analyzed automatically when analysis is enabled.
5. Matching collection faces enter **Face enrollment**. Review the outlined face and supporting reference, select entries, then choose **Confirm & enroll selected** or **Reject selected**.
6. Use **Scan collection** to compare older images against the expanded reference set after bulk approval. Ordinary identity suggestions can still be reviewed in image details.

Face matching never automatically assigns a person's identity. Removing consent
excludes that model from subsequent matching. Deleting a model deletes its reference
embeddings and matches through database foreign keys. Reference embeddings remain
in the private local SQLite catalog and are omitted from browser responses and
metadata exports. Queue embeddings are also private and are deleted with the model's references when consent is withdrawn. A raw database backup includes this data.

The persistent queue compares only against existing enrolled references for that model. Pending faces never become references. Bulk confirmation checks crop geometry, model membership, recognition configuration, supporting reference and current threshold before adding the selected faces. It preserves the primary assignment in group photos. Rejection survives reanalysis; rejecting an already approved face identity removes its matching reference. See [collections-enrollment.md](collections-enrollment.md) for the full workflow and API.

The default cosine threshold is 0.50. This is a configurable application default,
not a calibrated guarantee of identity. Higher thresholds reduce suggestions;
pose, lighting, occlusion and reference quality affect similarity. Use several
clear, distinct reference photos and review suggested matches. No demographic,
emotion, attractiveness or sensitive-attribute classifier is included.

## Analysis states

- `pending`: queued or awaiting a worker.
- `done`: face detection and object detection completed.
- `partial`: at least one detector completed, while another detector or matching
  step was unavailable or failed.
- `unavailable`: neither detector could run because runtime/models were missing.
- `error`: an attempted image decode or inference step failed without a successful
  detector result.

Existing successful boxes are retained when a later run cannot use an engine.
Always inspect the state and error text alongside the boxes. Retry analysis after
installing models or correcting paths. User-entered tags are retained verbatim.

## Sources and model provenance

The application adapter was implemented from the documented model formats and
OpenCV APIs; upstream wrapper source is not bundled.

- [OpenCV Zoo YuNet model and API](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet)
- [OpenCV Zoo SFace model and API](https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface)
- [OpenCV Zoo YOLOX model and inference reference](https://github.com/opencv/opencv_zoo/tree/main/models/object_detection_yolox)
- [Official YuNet asset and digest](https://huggingface.co/opencv/opencv_zoo/blob/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx)
- [Official SFace asset and digest](https://huggingface.co/opencv/opencv_zoo/blob/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx)
- [Official YOLOX asset and digest](https://huggingface.co/opencv/opencv_zoo/blob/main/models/object_detection_yolox/object_detection_yolox_2022nov.onnx)

The upstream model folders include their license documents (YuNet MIT; SFace and
YOLOX Apache 2.0). Review upstream model provenance for your intended distribution.
