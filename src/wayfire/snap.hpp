/* Ashref OS: where a picture has to lie to be drawn dot for dot.
 *
 * Windows have places and sizes in whole logical pixels. At 125 % such a place lies between two dots of the display (3 is 3.75 dots), and a
 * window 301 wide would be 376.25 dots wide although its program drew 377. Stretched onto that, every letter turns soft. */
#pragma once
#include <cmath>
#include <wayfire/geometry.hpp>
#include <wayfire/opengl.hpp>
#include <wayfire/scene-render.hpp>
#include <wayfire/unstable/wlr-surface-node.hpp>

namespace snap
{
struct place_t
{
    gl_geometry at;        /* in logical coordinates */
    wlr_box dots;          /* the same in dots, from the top left of the target, before it is turned */
};

/* How many dots the picture of a surface has, or nothing when it is turned. */
inline wf::dimensions_t size_of(const wf::scene::wlr_surface_node_t *node)
{
    auto surface = node->get_surface();
    if (!surface || (surface->current.transform != WL_OUTPUT_TRANSFORM_NORMAL))
    {
        return {0, 0};
    }

    const auto& now = surface->current;
    return now.viewport.has_src ? wf::dimensions_t{(int)std::lround(now.viewport.src.width), (int)std::lround(now.viewport.src.height)} :
           wf::dimensions_t{now.buffer_width, now.buffer_height};
}

inline place_t place(const wf::render_target_t& target, wlr_box box, wf::dimensions_t picture)
{
    double wide = target.subbuffer ? target.subbuffer->width : target.viewport_width;
    double high = target.subbuffer ? target.subbuffer->height : target.viewport_height;
    if (target.wl_transform & 1)
    {
        std::swap(wide, high);
    }

    const auto all = target.geometry;
    const double kx = wide / all.width, ky = high / all.height;
    auto side = [] (double from, double length, int own, int& start, int& size)
    {
        start = std::lround(from);
        size  = (own > 0) && (std::abs(own - length) < 1.5) ? own : std::max(1, (int)std::lround(from + length) - start);
    };
    place_t out;
    side((box.x - all.x) * kx, box.width * kx, picture.width, out.dots.x, out.dots.width);
    side((box.y - all.y) * ky, box.height * ky, picture.height, out.dots.y, out.dots.height);
    out.at.x1 = all.x + out.dots.x / kx;
    out.at.y1 = all.y + out.dots.y / ky;
    out.at.x2 = all.x + (out.dots.x + out.dots.width) / kx;
    out.at.y2 = all.y + (out.dots.y + out.dots.height) / ky;
    return out;
}

inline bool whole(double scale)
{
    return std::abs(scale - std::round(scale)) < 0.001;
}
}
