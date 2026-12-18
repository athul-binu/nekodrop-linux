# SPDX-License-Identifier: GPL-2.0-only
"""GTK/Cairo adaptation of Lucas Marques's Hairline laptop.
See assets/HAIRLINE-LICENSE. Cat path from NekoDrop's cat-mark.svg.
"""
from math import cos, exp, pi, radians, sin, tau

import cairo
from gi.repository import Adw, Gtk


def ink(ctx, value, alpha=1):
    ctx.set_source_rgba(*[int(value[i:i + 2], 16) / 255 for i in (0, 2, 4)], alpha)


def laptop(ctx, angle, dark):
    """Orthographic projection. Rotate the lid about its own hinge."""
    w, d, thickness = 150, 106, 5
    c, s = cos(radians(angle)), sin(radians(angle))
    edge, detail = ("c5c0ff", "a699f1") if dark else ("453792", "8474cb")
    metal, bevel = ("433b70", "635996") if dark else ("f4f2ff", "d1c9fc")
    ctx.set_line_join(cairo.LINE_JOIN_ROUND)

    def project(x, y, z):
        return (.82 * (x - 75) - .572 * (y - 53),
                .46 * (.572 * (x - 75) + .82 * (y - 53)) - .89 * z + 40)

    def plane(rect, lid=False, offset=0, radius=3, fill=None, stroke=edge, weight=1.25):
        x1, y1, x2, y2 = rect
        ctx.new_path()
        for j, (x, y) in enumerate(((x2-radius, y2-radius), (x1+radius, y2-radius),
                                     (x1+radius, y1+radius), (x2-radius, y1+radius))):
            for i in range(5):
                a = (j + i / 4) * pi / 2
                u, v = x + radius * cos(a), y + radius * sin(a)
                pt = project(u, v * c - offset * s, 6 + v * s + offset * c) if lid else project(u, v, offset)
                ctx.line_to(*pt)
        ctx.close_path()
        if fill:
            ink(ctx, fill)
            ctx.fill_preserve()
        if stroke:
            ink(ctx, stroke)
            ctx.set_line_width(weight)
            ctx.stroke()
        else:
            ctx.new_path()

    for height in (0, thickness):
        plane((0, 0, w, d), offset=height, radius=7, fill=bevel if height == 0 else metal, weight=1.65)
    plane((12, 6, 138, 57), offset=thickness, stroke=detail, fill=bevel)
    unit = 8.6
    for row, widths in enumerate(([1] * 13 + [1.5], [1.5] + [1] * 13, [1.75] + [1] * 11 + [1.75],
                                  [2.25] + [1] * 10 + [2.25], [1] * 4 + [5.5] + [1] * 5)):
        x, y = 13, 9 + row * 9.3
        for width in widths:
            plane((x, y, x + width * unit - 1.6, y + 7.2), offset=thickness, radius=1,
                  stroke=detail, weight=.6, fill=metal)
            x += width * unit
    plane((43, 63, 107, 99), offset=thickness, stroke=detail, weight=1)
    for offset in (2, -1):
        plane((0, 0, w, d), True, offset, 7, bevel if offset == 2 else metal, weight=1.6)
    plane((5, 8, 145, 101), True, -1, 3, "7560df" if dark else "7053df", weight=1)
    plane((74, 102.5, 76, 104.5), True, -1, 1, edge, None)
    # Map the upstream mark into the plane of the display.
    origin = project(75, 54*c+s, 6+54*s-c)
    ctx.save()
    ctx.transform(cairo.Matrix(.82, .46*.572, .572*c, .89*s-.46*.82*c, *origin))
    ctx.scale(1.52, 1.52)
    ctx.translate(-16, -16)
    ctx.move_to(16, 6.32)
    ctx.curve_to(17.97, 6.32, 19.35, 6.75, 20.5, 7.12)
    ctx.line_to(26.3, 2.46)
    ctx.curve_to(26.96, 1.92, 28, 2.03, 28.1, 3.23)
    ctx.line_to(28.87, 12.6)
    ctx.curve_to(29.81, 13.78, 30.5, 16.1, 30.5, 19)
    ctx.curve_to(30.5, 26.29, 23.59, 29.89, 16, 29.89)
    ctx.curve_to(8.41, 29.89, 1.5, 26.29, 1.5, 19)
    ctx.curve_to(1.5, 16.1, 2.19, 13.78, 3.13, 12.6)
    ctx.line_to(3.9, 3.23)
    ctx.curve_to(4, 2.03, 5.04, 1.92, 5.7, 2.46)
    ctx.line_to(11.5, 7.12)
    ctx.curve_to(12.65, 6.75, 14.03, 6.32, 16, 6.32)
    ink(ctx, "ffffff")
    ctx.fill()
    ink(ctx, "5840b9")
    for x in (10.82, 21.18):
        ctx.arc(x, 18.56, 1.75, 0, tau)
        ctx.fill()
    ctx.restore()


class Radar(Gtk.DrawingArea):
    def __init__(self):
        super().__init__(hexpand=True, vexpand=True, content_height=166)
        self.active = self.has_peers = self.ticking = False
        self.angle = self.goal = 100
        self.last = 0
        self.phase = 0
        self.set_draw_func(self.render)
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", lambda _, x, y: self.aim(118 - 55*y/max(self.get_height(), 1)))
        motion.connect("leave", lambda *_: self.aim(100))
        self.add_controller(motion)

    def aim(self, goal):
        self.goal = goal
        if not self.ticking and self.get_settings().get_property("gtk-enable-animations"):
            self.ticking = True
            self.last = 0
            self.add_tick_callback(self.advance)

    def advance(self, widget, clock):
        now = clock.get_frame_time()
        delta = min((now - self.last) / 1e6, .05)
        self.last = now
        self.phase = (self.phase + delta / 3.2) % 1
        self.angle += (self.goal - self.angle) * (1 - exp(-12 * delta))
        self.ticking = (self.active or abs(self.angle-self.goal) > .1) and self.get_settings().get_property("gtk-enable-animations")
        self.queue_draw()
        return self.ticking

    def update(self, active, has_peers):
        self.active = active
        self.has_peers = has_peers
        self.aim(100)
        self.queue_draw()

    def render(self, widget, ctx, width, height):
        dark = Adw.StyleManager.get_default().get_dark()
        color = "b2a3ff" if dark else "8365e0"
        ctx.translate(width / 2, height / 2)
        unit = min(width / 390, height / 264, 1.35)
        ctx.scale(unit, unit)
        ctx.push_group()
        ctx.set_line_width(1)
        for r, alpha in [(69, .30), (98, .23), (129, .16), (161, .10), (195, .065)]:
            ctx.arc(0, 0, r, 0, tau)
            ink(ctx, color, alpha * .18)
            ctx.fill_preserve()
            ink(ctx, color, alpha)
            ctx.stroke()
        for i in range(60):
            ctx.rotate(pi/30)
            ctx.move_to(129, 0)
            ctx.line_to(136 if i % 5 == 0 else 131.5, 0)
            ink(ctx, color, .38 if i % 5 == 0 else .24)
            ctx.stroke()
        if self.active:
            ctx.arc(0, 0, 51 + self.phase*155, 0, tau)
            ink(ctx, color, .46 * (1-self.phase))
            ctx.set_line_width(2)
            ctx.stroke()
        ctx.pop_group_to_source()
        half = height / (2 * unit)
        fade = cairo.LinearGradient(0, -half, 0, half)
        for pos, opacity in ((0, 0), (.15, 1), (.82, 1), (1, 0)):
            fade.add_color_stop_rgba(pos, 0, 0, 0, opacity)
        ctx.mask(fade)
        ctx.translate(-4, 0)
        scale = .43 if self.has_peers else .74
        ctx.scale(scale, scale)
        laptop(ctx, self.angle, dark)
