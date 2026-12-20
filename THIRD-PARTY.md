# Third-party components and model sources

The application code uses Python's standard library, Pillow, optional psutil, optional NumPy, and optional OpenCV. Dependency packages keep their respective licenses. No third-party source implementation or neural-network weights are embedded in the source release ZIP.

## Model assets

The model installer downloads official OpenCV Zoo assets and verifies the following pinned files. URLs may use the upstream `main` branch, but changed content is rejected unless it matches the pinned size and SHA-256.

| Asset | File | Bytes | SHA-256 | Upstream license |
| --- | --- | ---: | --- | --- |
| YuNet | `face_detection_yunet_2023mar.onnx` | 232,589 | `8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4` | MIT |
| SFace | `face_recognition_sface_2021dec.onnx` | 38,696,353 | `0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79` | Apache 2.0 |
| YOLOX-S | `object_detection_yolox_2022nov.onnx` | 35,858,002 | `c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063` | Apache 2.0 |

Primary sources checked during implementation:

- [OpenCV Zoo](https://github.com/opencv/opencv_zoo)
- [YuNet model and license](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet)
- [SFace model and license](https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface)
- [YOLOX model and license](https://github.com/opencv/opencv_zoo/tree/main/models/object_detection_yolox)
- [OpenCV face detection and recognition APIs](https://docs.opencv.org/4.x/d0/dd4/tutorial_dnn_face.html)
- [Official OpenCV model mirror](https://huggingface.co/opencv/opencv_zoo)

The recognition adapters implement the model interfaces independently. They do not bundle upstream Python adapter code. Model output labels describe the detector's training vocabulary, not all possible objects or guaranteed classifications.

## DuckDuckGo adapter references

The adapter uses the publicly reachable DuckDuckGo web image endpoint, not an official contracted image-search API. Search result metadata does not grant rights to reuse image content.

- [fastai/fastbook image search helper](https://github.com/fastai/fastbook/blob/master/utils.py)
- [SearXNG DuckDuckGo engine](https://github.com/searxng/searxng/blob/master/searx/engines/duckduckgo.py)
- [DDGS upstream](https://github.com/deedy5/ddgs)

The implementation obtains a fresh query token, persists only pagination offsets, validates the response shape and surfaces challenges. No upstream source is vendored.

## Termux package references

- [Termux OpenCV Python bindings](https://github.com/termux/termux-packages/blob/master/x11-packages/opencv/opencv-python.subpackage.sh)
- [Termux OpenCV Python metadata wrapper](https://github.com/termux/termux-packages/blob/master/x11-packages/python-opencv-python/build.sh)
- [Termux package repository](https://github.com/termux/termux-packages)

## Test fixtures

Real-inference verification used externally downloaded fixtures only in the build scratch directory. Fixture images, model weights, runtime wheels, local passwords and verification catalogs are excluded from the release archive. The default test suite does not download external data.
