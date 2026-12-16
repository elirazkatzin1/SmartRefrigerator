"""Where the cameras' views overlap, so a product seen by two cameras is counted once.

Measured on door event 0032_98dec90b9e9481a4 (28/11/2026), with the cameras in their final positions
and the images no longer mirrored (firmware sets hmirror):
- Upper shelf: camera 1 sees one part (Rich's, cream cheese) and camera 4 the other (eggs). The mustard,
  mayonnaise and butter between them are at camera 1's right side and at camera 4's left side.
- Lower shelf: camera 2 sees one part (peppers, milk, sauce bottles) and camera 3 the other (tomatoes,
  carrots, grape juice, garlic sauce). The ketchup, cheese, sweet chili and cucumbers between them are at
  camera 2's left side and at camera 3's right side (camera 2 sees all 3 cucumbers, camera 3 two of them).
Re-measured on door event 9c19d15b490fef98 (16/12/2026) after camera 1 was moved: the two upper cameras
now share only a narrow strip. Camera 4 sees the white cheese (0.05) and an egg cut off at its left edge
(0.03); camera 1 sees the same white cheese (0.64, further back on the shelf, so further left) and the same
egg cut off at its right edge (0.92). The egg in front of the white cheese in camera 1 (0.71) and the whole
egg in front of the cream cheese in camera 4 (0.12) are each seen by one camera only: 5 eggs in all.
Camera 1's strip is wider than what it shares, which is fine as long as camera 4 sees no more of a product
inside its own strip (the higher count is taken). The lower cameras shared no product on 16/12; their strip
was left as is.
The two shelves don't overlap. The strips are a little wider than the shared products: a product only
one camera sees inside a strip is still counted, while a shared one outside it would be counted twice.
Measure again if a camera is moved or turned.
"""
from dataclasses import dataclass

# The width of the cameras' frames (FRAMESIZE_SVGA in the firmware), to turn box pixels into a fraction
FRAME_WIDTH = 800


@dataclass(frozen=True)
class Overlap:
    """Two cameras that see the same strip of the fridge.

    zones maps each of the two cameras to the horizontal range of its image, as a fraction of the
    width from 0 (left) to 1 (right), in which it sees that strip. A detection whose box center is
    in that range may also be seen by the other camera.
    """
    zones: dict[int, tuple[float, float]]


CAMERA_OVERLAPS = (
    # Upper shelf: white cheese and one egg (16/12)
    Overlap(zones={1: (0.60, 1.0), 4: (0.0, 0.10)}),
    # Lower shelf: ketchup, cheese, sweet chili, cucumbers
    Overlap(zones={2: (0.0, 0.30), 3: (0.66, 1.0)}),
)
