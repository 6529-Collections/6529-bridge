"""Local continuation checks on a previously prepared signed history."""


def recheck(wrong, packet, full, weights, memo):
    a, p, digest, current, successor, openings, frames = packet

    def refuse(*fields):
        wrong(fields, weights, memo, "BadSequence()")

    def change(data):
        return bytes([data[0] ^ 1]) + data[1:]

    # Keep lengths and every other field unchanged.
    refuse(a, p, change(digest), current, successor, openings, frames)
    refuse((change(a[0]), a[1]), p, digest, current, successor, openings, frames)
    refuse(a, (change(p[0]), p[1]), digest, current, successor, openings, frames)
    refuse(a, p, digest, current, successor, [change(openings[0])], frames)
    altered = (change(frames[0][0]), *frames[0][1:])
    refuse(a, p, digest, current, successor, openings, (altered, *frames[1:]))
    refuse(a, p, digest, current, successor, openings, frames[:-1])
    refuse(a, p, digest, current, successor, openings, (*frames, frames[-1]))
    if len(frames) >= 2:
        refuse(a, p, digest, current, successor, openings, frames[::-1])
    refuse(*full)
