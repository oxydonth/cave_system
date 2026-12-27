"""The invented camera of these tests, and the names Home Assistant gives its entities: the ones
docs/cameras.md tells an owner to write into ``cameras.yaml`` (tests/docs/test_camera_guide.py).

Nothing of Home Assistant is imported here, so that the document check can read it.
"""

from typing import Final

CAMERA_NAME: Final = "Hall"
MOTION: Final = "event.hall_motion"
DETECTION: Final = "switch.hall_motion_detection"
LIVE: Final = "camera.hall_live_view"
