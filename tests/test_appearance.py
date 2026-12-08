"""Clothing colour descriptor on synthetic pictures."""

from __future__ import annotations

import numpy as np

from padel.players.appearance import DESCRIPTOR_SIZE, blend, describe, distance


def person(colour_bgr: tuple[int, int, int]) -> np.ndarray:
    frame = np.full((200, 200, 3), (60, 140, 60), dtype=np.uint8)  # grass
    frame[40:160, 80:120] = colour_bgr  # whole body one colour
    return frame


BOX = (80.0, 40.0, 120.0, 160.0)


def test_descriptor_is_normalised() -> None:
    look = describe(person((200, 60, 30)), BOX)
    assert look is not None
    assert len(look) == DESCRIPTOR_SIZE
    assert abs(sum(look) - 2.0) < 1e-9  # two parts, each sums to 1


def test_same_colour_is_close_and_different_colours_are_far() -> None:
    blue = describe(person((200, 60, 30)), BOX)
    blue2 = describe(person((190, 70, 40)), BOX)
    red = describe(person((30, 40, 200)), BOX)
    assert distance(blue, blue2) < 0.3
    assert distance(blue, red) > 0.8


def test_black_and_white_clothes_are_told_apart() -> None:
    black = describe(person((20, 20, 20)), BOX)
    white = describe(person((240, 240, 240)), BOX)
    assert distance(black, white) > 0.9


def test_tiny_boxes_have_no_descriptor_and_unknown_is_neutral() -> None:
    assert describe(person((0, 0, 255)), (10.0, 10.0, 12.0, 14.0)) is None
    assert distance(None, None) == 0.5


def test_blend_moves_towards_new_look() -> None:
    a = describe(person((200, 60, 30)), BOX)
    b = describe(person((30, 40, 200)), BOX)
    assert a is not None and b is not None
    mixed = blend(a, b, 0.5)
    assert distance(mixed, a) < distance(b, a)


def test_black_and_white_outfits_stay_apart_under_dim_light() -> None:
    import numpy as np

    from padel.players.appearance import describe, distance

    def person(torso: int, legs: int) -> np.ndarray:
        img = np.full((200, 100, 3), 40, np.uint8)
        img[36:100] = torso  # torso band of the box (0.18-0.50 of 200 px)
        img[110:170] = legs
        return img

    box = (0.0, 0.0, 100.0, 200.0)
    white_black = describe(person(200, 30), box)
    black_white = describe(person(30, 200), box)
    dim_white_black = describe(person(150, 30), box)  # white shirt in shade
    bright_black_white = describe(person(80, 190), box)  # black shirt in sun
    assert distance(white_black, black_white) > 0.8
    assert distance(dim_white_black, bright_black_white) > 0.5
    assert distance(white_black, dim_white_black) < 0.4
