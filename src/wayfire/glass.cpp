/* Ashref OS: liquid glass.
 *
 * What lies behind a pane is seen through it as through a thick piece of clear glass: slightly soft in the middle, and bent, mirrored
 * and split into its colours along the rounded edge, with light on the rim. It is worked out for every frame from what is really
 * behind the pane, so a window that moves under a bar is bent by it while it moves.
 *
 * The shape of the glass is read from the picture of the pane itself: where it covers more than a shadow does there is glass. A soft
 * copy of that shape tells for every point how far it is from the edge and which way the edge is.
 *
 * The parts that find out what has to be drawn again, and the blur, come from Wayfire's own "blur" plugin 0.9.0:
 *
 * The MIT License (MIT)
 * Copyright (c) 2018 Ilia Bozhinov
 * Copyright (c) 2018 Scott Moreau
 */
#include <cmath>
#include <functional>
#include <list>
#include <memory>
#include <vector>
#include <glm/ext/matrix_transform.hpp>
#include "snap.hpp"
#include <wayfire/core.hpp>
#include <wayfire/geometry.hpp>
#include <wayfire/matcher.hpp>
#include <wayfire/opengl.hpp>
#include <wayfire/output.hpp>
#include <wayfire/output-layout.hpp>
#include <wayfire/plugin.hpp>
#include <wayfire/region.hpp>
#include <wayfire/render-manager.hpp>
#include <wayfire/scene-render.hpp>
#include <wayfire/scene.hpp>
#include <wayfire/signal-definitions.hpp>
#include <wayfire/signal-provider.hpp>
#include <wayfire/view-transform.hpp>
#include <wayfire/view.hpp>

static const char *plain_vertex = R"(
#version 100
attribute highp vec2 position;
varying highp vec2 uv;
void main() {
    gl_Position = vec4(position.xy, 0.0, 1.0);
    uv = (position.xy + vec2(1.0, 1.0)) / 2.0;
})";

static const char *down_fragment = R"(
#version 100
precision highp float;
uniform vec2 hop;
uniform vec2 filled;       /* the part of the picture that is in use, and the last point in it */
uniform vec2 last;
uniform sampler2D picture;
varying highp vec2 uv;
vec4 look(vec2 at) { return texture2D(picture, min(at * filled, last)); }
void main() {
    vec4 sum = look(uv) * 4.0;
    sum += look(uv - hop);
    sum += look(uv + hop);
    sum += look(uv + vec2(hop.x, -hop.y));
    sum += look(uv - vec2(hop.x, -hop.y));
    gl_FragColor = sum / 8.0;
})";

static const char *up_fragment = R"(
#version 100
precision highp float;
uniform vec2 hop;
uniform vec2 filled;
uniform vec2 last;
uniform sampler2D picture;
varying highp vec2 uv;
vec4 look(vec2 at) { return texture2D(picture, min(at * filled, last)); }
void main() {
    vec4 sum = look(uv + vec2(-hop.x * 2.0, 0.0));
    sum += look(uv + vec2(-hop.x, hop.y)) * 2.0;
    sum += look(uv + vec2(0.0, hop.y * 2.0));
    sum += look(uv + vec2(hop.x, hop.y)) * 2.0;
    sum += look(uv + vec2(hop.x * 2.0, 0.0));
    sum += look(uv + vec2(hop.x, -hop.y)) * 2.0;
    sum += look(uv + vec2(0.0, -hop.y * 2.0));
    sum += look(uv + vec2(-hop.x, -hop.y)) * 2.0;
    gl_FragColor = sum / 12.0;
})";

/* the shape of the glass, a quarter as large as the pane */
static const char *shape_vertex = R"(
#version 100
attribute highp vec2 position;
attribute highp vec2 uv_in;
varying highp vec2 uvpos;
void main() {
    gl_Position = vec4(position.xy, 0.0, 1.0);
    uvpos = uv_in;
})";

static const char *shape_fragment = R"(
#version 100
@builtin_ext@
precision highp float;
@builtin@
uniform vec2 pixel;
varying highp vec2 uvpos;
uniform float edge;        /* how dense the thinnest glass is, about: what is thinner is the shadow a pane throws, not the pane */
float glass(vec2 at) { return smoothstep(edge, edge + 0.04, get_pixel(at).a); }
void main() {
    float sum = glass(uvpos + pixel * vec2(-1.0, -1.0)) + glass(uvpos + pixel * vec2(1.0, -1.0))
              + glass(uvpos + pixel * vec2(-1.0, 1.0)) + glass(uvpos + pixel * vec2(1.0, 1.0));
    gl_FragColor = vec4(sum / 4.0);
})";

static const char *glass_vertex = R"(
#version 100
attribute highp vec2 position;
attribute highp vec2 uv_in;
varying highp vec2 uvpos;
uniform mat4 mvp;
void main() {
    gl_Position = mvp * vec4(position, 0.0, 1.0);
    uvpos = uv_in;
})";

static const char *glass_fragment = R"(
#version 100
@builtin_ext@
precision highp float;
@builtin@
uniform mat4 behind;       /* from a place on the pane to the same place in the pictures of what is behind it */
uniform vec2 pixel;         /* one pixel of the screen, in parts of the pane */
uniform vec2 mask_dot;     /* one pixel of the shape */
uniform float sat;
uniform float bend;        /* how far the edge throws the light, in pixels */
uniform float split;       /* how much further blue goes than red */
uniform float light;
uniform float edge;        /* see above */
uniform sampler2D soft;
uniform sampler2D sharp;
uniform sampler2D shape;
uniform vec4 soft_part;    /* how much of these pictures is in use, and the last point in it */
uniform vec4 sharp_part;
varying highp vec2 uvpos;

vec3 milky(vec2 at) { return texture2D(soft, min(at * soft_part.xy, soft_part.zw)).rgb; }
vec3 clear_at(vec2 at) { return texture2D(sharp, min(at * sharp_part.xy, sharp_part.zw)).rgb; }

vec2 place(vec2 at) { return (behind * vec4(at - 0.5, 0.0, 1.0)).xy + 0.5; }

void main()
{
    vec4 pane = get_pixel(uvpos);
    float inside = smoothstep(edge - 0.01, edge + 0.04, pane.a);
    if (pane.a > 0.995 || inside <= 0.0) {
        gl_FragColor = pane;
        return;
    }
    float here = texture2D(shape, uvpos).r;
    if (here > 0.985) {        /* flat glass, which is most of a pane: nothing is bent here */
        vec3 flat_ = milky(place(uvpos));
        flat_ = mix(vec3(dot(flat_, vec3(0.2126, 0.7152, 0.0722))), flat_, sat);
        gl_FragColor = pane + (1.0 - pane.a) * inside * vec4(clamp(flat_, 0.0, 1.0), 1.0);
        return;
    }
    /* which way it is to the edge: wide steps, as the shape is a small picture */
    vec2 slope = vec2(texture2D(shape, uvpos - vec2(mask_dot.x * 1.5, 0.0)).r - texture2D(shape, uvpos + vec2(mask_dot.x * 1.5, 0.0)).r,
                      texture2D(shape, uvpos - vec2(0.0, mask_dot.y * 1.5)).r - texture2D(shape, uvpos + vec2(0.0, mask_dot.y * 1.5)).r);
    float steep = length(slope);
    vec2 out_ = steep > 0.0005 ? slope / steep : vec2(0.0);
    float depth = clamp((here - 0.5) * 2.0, 0.0, 1.0);        /* 0 at the edge, 1 where the pane is flat */
    float round_ = 1.0 - depth;
    float throw_ = bend * round_ * round_ * smoothstep(0.0, 0.02, steep);
    vec2 way = -out_ * throw_ * pixel;

    vec2 r = place(uvpos + way * (1.0 - split)), g = place(uvpos + way), b = place(uvpos + way * (1.0 + split));
    vec3 clear_ = vec3(clear_at(r).r, clear_at(g).g, clear_at(b).b);
    vec3 milk = vec3(milky(r).r, milky(g).g, milky(b).b);
    vec3 seen = mix(milk, clear_, smoothstep(0.10, 0.75, round_) * 0.72);
    float grey = dot(seen, vec3(0.2126, 0.7152, 0.0722));
    seen = mix(vec3(grey), seen, sat);

    /* light from the upper left, and what leaves the glass again at the lower right */
    float facing = dot(out_, vec2(-0.55, 0.835));
    float lit = max(facing, 0.0), back = max(-facing, 0.0), near_ = round_ * round_;
    float rim = near_ * near_ * round_;                       /* no pow(): some drivers make black of pow(0.0, n) */
    float shine = rim * (0.20 + 0.80 * lit * lit + 0.46 * back * back * back);
    float shade_ = near_ * (1.0 - rim) * 0.10;
    seen = seen * (1.0 - shade_) + vec3(shine * light);
    gl_FragColor = pane + (1.0 - pane.a) * inside * vec4(clamp(seen, 0.0, 1.0), 1.0);
})";

struct look_t
{
    wf::option_wrapper_t<double> saturation{"ashref-glass/saturation"};
    wf::option_wrapper_t<double> offset{"ashref-glass/offset"};
    wf::option_wrapper_t<int> degrade{"ashref-glass/degrade"};
    wf::option_wrapper_t<int> iterations{"ashref-glass/iterations"};
    wf::option_wrapper_t<double> bend{"ashref-glass/bend"};
    wf::option_wrapper_t<double> split{"ashref-glass/split"};
    wf::option_wrapper_t<double> light{"ashref-glass/light"};
    wf::option_wrapper_t<double> rim{"ashref-glass/rim"};
    wf::option_wrapper_t<double> edge{"ashref-glass/edge"};
};

static const float whole[] = {-1.0f, -1.0f, 1.0f, -1.0f, 1.0f, 1.0f, -1.0f, 1.0f};
static const float corners[] = {0.0f, 0.0f, 1.0f, 0.0f, 1.0f, 1.0f, 0.0f, 1.0f};

static int round_up(int x, int mod)
{
    return mod * int((x + mod - 1) / mod);
}

/* The smallest box around `box` that can be divided by `degrade`, so that the shrunk picture does not flicker. */
static wf::geometry_t sanitize(wf::geometry_t box, int degrade, wf::geometry_t bounds)
{
    wf::geometry_t out;
    out.x     = degrade * int(box.x / degrade);
    out.y     = degrade * int(box.y / degrade);
    out.width = round_up(box.width, degrade);
    out.height = round_up(box.height, degrade);
    if (out.x + out.width < box.x + box.width)
    {
        out.width += degrade;
    }

    if (out.y + out.height < box.y + box.height)
    {
        out.height += degrade;
    }

    return wf::clamp(out, bounds);
}

static wf::pointf_t center(wf::geometry_t g)
{
    return {g.x + g.width / 2.0, g.y + g.height / 2.0};
}

class glass_t
{
    /* The pictures the glass is made with. They are shared by all panes and only ever grow: making a new one for every pane and every
     * frame is what a graphics driver is slowest at. So a picture is mostly larger than what is in it. */
    static const int LEVELS = 6;
    wf::framebuffer_t work[LEVELS][2], sharp;
    wf::geometry_t taken{0, 0, 1, 1};
    int soft_w = 1, soft_h = 1;
    OpenGL::program_t down, up, shape, blend;

    static void room(wf::framebuffer_t& fb, int w, int h)
    {
        if ((fb.viewport_width < w) || (fb.viewport_height < h))
        {
            fb.allocate(std::max(fb.viewport_width, round_up(w, 64)), std::max(fb.viewport_height, round_up(h, 64)));
        }
    }

    void pass(OpenGL::program_t& program, wf::framebuffer_t& in, int from_w, int from_h, wf::framebuffer_t& out, int w, int h, float offset,
        int level, const wf::region_t *part)
    {
        out.bind();
        GL_CALL(glViewport(0, 0, w, h));
        program.uniform2f("hop", offset * 0.5f / std::max(from_w, 1), offset * 0.5f / std::max(from_h, 1));
        program.uniform2f("filled", 1.0f * from_w / in.viewport_width, 1.0f * from_h / in.viewport_height);
        program.uniform2f("last", (from_w - 0.5f) / in.viewport_width, (from_h - 0.5f) / in.viewport_height);
        GL_CALL(glBindTexture(GL_TEXTURE_2D, in.tex));
        if (!part)
        {
            GL_CALL(glDisable(GL_SCISSOR_TEST));
            GL_CALL(glDrawArrays(GL_TRIANGLE_FAN, 0, 4));
            return;
        }

        GL_CALL(glEnable(GL_SCISSOR_TEST));
        for (auto& b : *part * (1.0 / (1 << level)))
        {
            GL_CALL(glScissor(b.x1, h - b.y2, b.x2 - b.x1, b.y2 - b.y1));
            GL_CALL(glDrawArrays(GL_TRIANGLE_FAN, 0, 4));
        }

        GL_CALL(glDisable(GL_SCISSOR_TEST));
    }

    /* Dual kawase: shrink, then grow again. It starts from work[0][0] and ends there too, or in `result`, which has just that size. */
    void blur(int w, int h, int times, float offset, const wf::region_t *part, wf::framebuffer_t *result = nullptr)
    {
        times = std::max(1, std::min(times, LEVELS));
        auto wide = [=] (int i) { return std::max(1, w >> i); };
        auto high = [=] (int i) { return std::max(1, h >> i); };
        for (int i = 0; i < times; i++)
        {
            room(work[i][0], wide(i), high(i));
            room(work[i][1], wide(i), high(i));
        }

        GL_CALL(glDisable(GL_BLEND));
        wf::framebuffer_t *in = &work[0][0];
        int from = 0;
        down.use(wf::TEXTURE_TYPE_RGBA);
        down.attrib_pointer("position", 2, 0, whole);
        for (int i = 0; i < times; i++)
        {
            auto out = &work[i][i ? 0 : 1];
            pass(down, *in, wide(from), high(from), *out, wide(i), high(i), offset, i, part);
            in   = out;
            from = i;
        }

        down.deactivate();
        up.use(wf::TEXTURE_TYPE_RGBA);
        up.attrib_pointer("position", 2, 0, whole);
        for (int i = times - 1; i >= 0; i--)
        {
            auto out = i ? &work[i][1] : result ? result : &work[0][0];
            pass(up, *in, wide(from), high(from), *out, wide(i), high(i), offset, i, part);
            in   = out;
            from = i;
        }

        up.deactivate();
        GL_CALL(glEnable(GL_BLEND));
        GL_CALL(glBlendFunc(GL_ONE, GL_ONE_MINUS_SRC_ALPHA));
        GL_CALL(glBindTexture(GL_TEXTURE_2D, 0));
    }

    static void copy(const wf::render_target_t& from, wf::framebuffer_t& to, wf::geometry_t box, int w, int h)
    {
        room(to, w, h);
        GL_CALL(glBindFramebuffer(GL_READ_FRAMEBUFFER, from.fb));
        GL_CALL(glBindFramebuffer(GL_DRAW_FRAMEBUFFER, to.fb));
        GL_CALL(glBlitFramebuffer(box.x, from.viewport_height - box.y - box.height, box.x + box.width, from.viewport_height - box.y,
            0, 0, w, h, GL_COLOR_BUFFER_BIT, GL_LINEAR));
    }

  public:
    look_t look;

    glass_t()
    {
        OpenGL::render_begin();
        down.set_simple(OpenGL::compile_program(plain_vertex, down_fragment));
        up.set_simple(OpenGL::compile_program(plain_vertex, up_fragment));
        shape.compile(shape_vertex, shape_fragment);
        blend.compile(glass_vertex, glass_fragment);
        OpenGL::render_end();
    }

    ~glass_t()
    {
        OpenGL::render_begin();
        for (auto& level : work)
        {
            level[0].release();
            level[1].release();
        }

        sharp.release();

        for (auto program : {&down, &up, &shape, &blend})
        {
            program->free_resources();
        }

        OpenGL::render_end();
    }

    /* how far the blur reaches, in pixels of the framebuffer */
    int radius()
    {
        return std::pow(2, look.iterations + 1) * look.offset * look.degrade + 2;
    }

    /* how far the edge throws the light, in logical pixels */
    int reach()
    {
        return std::ceil(look.bend * (1.0 + look.split));
    }

    void prepare(const wf::render_target_t& target, const wf::region_t& damage)
    {
        if (damage.empty())
        {
            return;
        }

        int degrade = look.degrade;
        auto box    = sanitize(target.framebuffer_box_from_geometry_box(wlr_box_from_pixman_box(damage.get_extents())), degrade,
            target.framebuffer_box_from_geometry_box(target.geometry));
        int w = std::max(1, box.width / degrade), h = std::max(1, box.height / degrade);
        wf::region_t part;
        for (auto b : damage)
        {
            part |= target.framebuffer_box_from_geometry_box(wlr_box_from_pixman_box(b));
        }

        part += -wf::point_t{box.x, box.y};
        part *= 1.0 / degrade;
        OpenGL::render_begin(target);
        copy(target, work[0][0], box, w, h);
        copy(target, sharp, box, box.width, box.height);
        blur(w, h, look.iterations, look.offset, &part);
        OpenGL::render_end();
        taken  = box;
        soft_w = w;
        soft_h = h;
    }

    /* The soft copy of the shape of a pane. It is made before the picture behind the pane is, as both use the same buffers; and only
     * when the pane itself has changed: what moves behind it does not change its shape. */
    void outline(wf::texture_t pane, wlr_box box, float scale, wf::framebuffer_t& mask, bool changed)
    {
        int w = std::max(1, int(box.width * scale / 4)), h = std::max(1, int(box.height * scale / 4));
        if (!changed && (mask.viewport_width == w) && (mask.viewport_height == h))
        {
            return;
        }

        OpenGL::render_begin();
        mask.allocate(w, h);
        room(work[0][0], w, h);
        work[0][0].bind();
        GL_CALL(glViewport(0, 0, w, h));
        GL_CALL(glDisable(GL_BLEND));
        shape.use(pane.type);
        shape.attrib_pointer("position", 2, 0, whole);
        shape.attrib_pointer("uv_in", 2, 0, corners);
        shape.uniform2f("pixel", 1.0f / (box.width * scale), 1.0f / (box.height * scale));
        shape.uniform1f("edge", look.edge);
        shape.set_active_texture(pane);
        GL_CALL(glDrawArrays(GL_TRIANGLE_FAN, 0, 4));
        shape.deactivate();
        blur(w, h, 2, look.rim * scale, nullptr, &mask);
        OpenGL::render_end();
    }

    void render(wf::texture_t pane, wlr_box box, wf::dimensions_t dots, const wf::region_t& damage, const wf::render_target_t& target, wf::framebuffer_t& mask, bool plain)
    {
        const auto place = snap::place(target, box, dots);        /* sharp at every scale */
        OpenGL::render_begin(target);
        blend.use(pane.type);
        const float at[] = {
            place.at.x1, place.at.y2,
            place.at.x2, place.at.y2,
            place.at.x2, place.at.y1,
            place.at.x1, place.at.y1,
        };
        blend.attrib_pointer("position", 2, 0, at);
        blend.attrib_pointer("uv_in", 2, 0, corners);

        /* what is behind was copied for the damaged part only: from places on the pane to places in that copy */
        auto view = target.wl_transform || target.subbuffer ? target.framebuffer_box_from_geometry_box(box) : place.dots;
        glm::mat4 scale = glm::scale(glm::mat4(1.0), glm::vec3{1.0 * view.width / taken.width, 1.0 * view.height / taken.height, 1.0});
        auto cv = center(view), ct = center(taken);
        glm::mat4 shift = glm::translate(glm::mat4(1.0), glm::vec3{(cv.x - ct.x) / view.width, -(cv.y - ct.y) / view.height, 0.0});
        blend.uniformMatrix4f("behind", scale * shift * target.transform);
        blend.uniformMatrix4f("mvp", target.get_orthographic_projection());
        blend.uniform2f("pixel", 1.0f / box.width, 1.0f / box.height);
        blend.uniform2f("mask_dot", 1.0f / mask.viewport_width, 1.0f / mask.viewport_height);
        blend.uniform1i("soft", 1);
        blend.uniform1i("sharp", 2);
        blend.uniform1i("shape", 3);
        auto& soft = work[0][0];
        blend.uniform4f("soft_part", {1.0f * soft_w / soft.viewport_width, 1.0f * soft_h / soft.viewport_height,
            (soft_w - 0.5f) / soft.viewport_width, (soft_h - 0.5f) / soft.viewport_height});
        blend.uniform4f("sharp_part", {1.0f * taken.width / sharp.viewport_width, 1.0f * taken.height / sharp.viewport_height,
            (taken.width - 0.5f) / sharp.viewport_width, (taken.height - 0.5f) / sharp.viewport_height});
        blend.uniform1f("sat", look.saturation);
        blend.uniform1f("bend", plain ? 0.0f : (float)look.bend);
        blend.uniform1f("split", plain ? 0.0f : (float)look.split);
        blend.uniform1f("light", plain ? 0.0f : (float)look.light);
        blend.uniform1f("edge", look.edge);
        blend.set_active_texture(pane);
        GLuint pictures[] = {soft.tex, sharp.tex, mask.tex};
        for (int i = 0; i < 3; i++)
        {
            GL_CALL(glActiveTexture(GL_TEXTURE1 + i));
            GL_CALL(glBindTexture(GL_TEXTURE_2D, pictures[i]));
        }

        target.bind();
        for (const auto& b : damage)
        {
            target.logic_scissor(wlr_box_from_pixman_box(b));
            GL_CALL(glDrawArrays(GL_TRIANGLE_FAN, 0, 4));
        }

        for (int i = 2; i >= 0; i--)
        {
            GL_CALL(glActiveTexture(GL_TEXTURE1 + i));
            GL_CALL(glBindTexture(GL_TEXTURE_2D, 0));
        }

        GL_CALL(glActiveTexture(GL_TEXTURE0));
        GL_CALL(glBindTexture(GL_TEXTURE_2D, 0));
        blend.deactivate();
        OpenGL::render_end();
    }
};

static int padding_for(const wf::render_target_t& target, glass_t& glass)
{
    float scale = target.scale;
    if (target.subbuffer)
    {
        scale *= std::max(1.0 * target.subbuffer->width / target.geometry.width, 1.0 * target.subbuffer->height / target.geometry.height);
    }

    return std::ceil(glass.radius() / scale) + glass.reach();
}

namespace wf
{
namespace scene
{
class glass_node_t : public transformer_base_node_t
{
  public:
    std::function<glass_t*()> glass;
    wf::framebuffer_t mask;
    bool plain = false;                   /* frosted, but not bent: the windows of other programs */
    bool changed = true;                  /* the pane has another picture than when its shape was read */

    struct saved_t
    {
        wf::framebuffer_t pixels;
        wf::region_t region;
        wf::point_t from{0, 0};           /* where on the screen the first of the pixels belongs */
        bool taken = false;
    };

    std::list<saved_t> saved;

    glass_node_t(std::function<glass_t*()> glass, bool plain) : transformer_base_node_t(false), glass(glass), plain(plain)
    {}

    ~glass_node_t()
    {
        OpenGL::render_begin();
        for (auto& s : saved)
        {
            s.pixels.release();
        }

        mask.release();
        OpenGL::render_end();
    }

    std::string stringify() const override
    {
        return "ashref-glass";
    }

    void gen_render_instances(std::vector<render_instance_uptr>& instances, damage_callback push_damage, wf::output_t *shown_on) override;

    saved_t *acquire()
    {
        for (auto& s : saved)
        {
            if (!s.taken)
            {
                s.taken = true;
                return &s;
            }
        }

        saved.emplace_back();
        saved.back().taken = true;
        return &saved.back();
    }
};

class glass_instance_t : public transformer_render_instance_t<glass_node_t>
{
    glass_node_t::saved_t *kept = nullptr;

    wf::region_t opaque(int less)
    {
        if (self->get_children().size() == 1)
        {
            if (auto node = dynamic_cast<opaque_region_node_t*>(self->get_children().front().get()))
            {
                auto region = node->get_opaque_region();
                region.expand_edges(-less);
                return region;
            }
        }

        return {};
    }

    /* The size of the picture of the pane: its own, or that of the buffer its parts were put together in. */
    wf::dimensions_t dots(float scale, wlr_box box)
    {
        if (self->get_children().size() == 1)
        {
            if (auto node = dynamic_cast<wlr_surface_node_t*>(self->get_children().front().get()))
            {
                return snap::size_of(node);
            }
        }

        return {int(scale * box.width), int(scale * box.height)};
    }

  public:
    glass_instance_t(glass_node_t *self, damage_callback push_damage, wf::output_t *shown_on) :
        transformer_render_instance_t<glass_node_t>(self, push_damage, shown_on)
    {
        self->changed = true;             /* nobody was told what it did while it was not shown */
    }

    void transform_damage_region(wf::region_t& damage) override
    {
        self->changed = true;
    }

    void schedule_instructions(std::vector<render_instruction_t>& instructions, const wf::render_target_t& target, wf::region_t& damage) override
    {
        const int padding = padding_for(target, *self->glass());
        auto bbox   = self->get_bounding_box();
        auto padded = damage & bbox;
        if (((padded & target.geometry) ^ opaque(0)).empty())
        {
            for (auto& ch : this->children)
            {
                ch->schedule_instructions(instructions, target, damage);
            }

            return;
        }

        /* A larger part than the damaged one is drawn again, as its surroundings go into the glass. What did not have to change
         * is kept aside and put back afterwards. */
        padded.expand_edges(padding);
        padded &= bbox;
        padded &= target.geometry;
        wf::region_t ours = padded;
        kept = self->acquire();
        kept->region = target.framebuffer_region_from_geometry_region(padded) ^ target.framebuffer_region_from_geometry_region(damage);
        damage |= padded;

        OpenGL::render_begin();
        auto all = wlr_box_from_pixman_box(kept->region.get_extents());
        kept->from = {all.x, all.y};
        if ((kept->pixels.viewport_width < all.width) || (kept->pixels.viewport_height < all.height))
        {
            kept->pixels.allocate(std::max(kept->pixels.viewport_width, round_up(all.width, 64)),
                std::max(kept->pixels.viewport_height, round_up(all.height, 64)));
        }

        kept->pixels.bind();
        GL_CALL(glBindFramebuffer(GL_READ_FRAMEBUFFER, target.fb));
        for (const auto& b : kept->region)
        {
            GL_CALL(glBlitFramebuffer(b.x1, target.viewport_height - b.y2, b.x2, target.viewport_height - b.y1,
                b.x1 - all.x, b.y1 - all.y, b.x2 - all.x, b.y2 - all.y, GL_COLOR_BUFFER_BIT, GL_LINEAR));
        }

        OpenGL::render_end();
        instructions.push_back(render_instruction_t{.instance = this, .target = target, .damage = ours});
    }

    void render(const wf::render_target_t& target, const wf::region_t& damage) override
    {
        auto pane = get_texture(target.scale);
        auto bbox = self->get_bounding_box();
        if (!damage.empty())
        {
            auto glass  = self->glass();
            auto behind = damage ^ opaque(padding_for(target, *glass));
            glass->outline(pane, bbox, target.scale, self->mask, self->changed);
            self->changed = false;
            glass->prepare(target, behind);
            glass->render(pane, bbox, dots(target.scale, bbox), damage, target, self->mask, self->plain);
        }

        OpenGL::render_begin(target);
        GL_CALL(glBindFramebuffer(GL_READ_FRAMEBUFFER, kept->pixels.fb));
        for (const auto& b : kept->region)
        {
            GL_CALL(glBlitFramebuffer(b.x1 - kept->from.x, b.y1 - kept->from.y, b.x2 - kept->from.x, b.y2 - kept->from.y,
                b.x1, target.viewport_height - b.y2, b.x2, target.viewport_height - b.y1, GL_COLOR_BUFFER_BIT, GL_LINEAR));
        }

        kept->region.clear();
        kept->taken = false;
        kept = nullptr;
        OpenGL::render_end();
    }

    direct_scanout try_scanout(wf::output_t *output) override
    {
        return scene::try_scanout_from_list(children, output);
    }
};

void glass_node_t::gen_render_instances(std::vector<render_instance_uptr>& instances, damage_callback push_damage, wf::output_t *shown_on)
{
    auto one = std::make_unique<glass_instance_t>(this, push_damage, shown_on);
    if (one->has_instances())
    {
        instances.push_back(std::move(one));
    }
}
}
}

class ashref_glass_t : public wf::plugin_interface_t
{
    std::unique_ptr<glass_t> glass;
    wf::view_matcher_t of{"ashref-glass/views"}, frosted{"ashref-glass/plain"};
    std::vector<std::weak_ptr<wf::scene::transform_manager_node_t>> panes;

    wf::signal::connection_t<wf::scene::render_pass_begin_signal> on_pass = [=] (wf::scene::render_pass_begin_signal *ev)
    {
        /* What changes behind a pane changes the glass for some way around. Elsewhere on the screen nothing more has to be drawn. */
        auto wide = ev->damage;
        wide.expand_edges(padding_for(ev->target, *glass));
        wide &= ev->target.geometry;
        wf::region_t more;
        for (auto it = panes.begin(); it != panes.end();)
        {
            auto node = it->lock();
            if (!node)
            {
                it = panes.erase(it);
                continue;
            }

            ++it;
            auto own = node->get_transformer<wf::scene::glass_node_t>();
            if (!own)
            {
                continue;
            }

            /* Where it lies depends on who asks: on its workspace, on the whole layout, or in a picture of its own while it is moved
             * about as one. All of them are taken: too much is only drawn in vain. */
            for (auto box : {node->get_bounding_box(), own->get_bounding_box()})
            {
                more |= wide & box;
                for (auto& output : wf::get_core().output_layout->get_outputs())
                {
                    auto at = output->get_layout_geometry();
                    if (at.x || at.y)
                    {
                        more |= wide & (box + wf::point_t{at.x, at.y});
                    }
                }
            }
        }

        ev->damage |= more;
        ev->damage &= ev->target.geometry;
    };

    wf::signal::connection_t<wf::view_mapped_signal> on_mapped = [=] (wf::view_mapped_signal *ev)
    {
        add(ev->view);
    };

    void add(wayfire_view view)
    {
        auto nodes = view->get_transformed_node();
        const bool bent = of.matches(view);
        if ((bent || frosted.matches(view)) && !nodes->get_transformer<wf::scene::glass_node_t>())
        {
            nodes->add_transformer(std::make_shared<wf::scene::glass_node_t>([=] () { return glass.get(); }, !bent), wf::TRANSFORMER_BLUR);
            panes.push_back(nodes);
        }
    }

    void again()
    {
        wf::scene::damage_node(wf::get_core().scene(), wf::get_core().scene()->get_bounding_box());
    }

  public:
    void init() override
    {
        glass = std::make_unique<glass_t>();
        auto changed = [=] () { again(); };
        for (auto o : {&glass->look.saturation, &glass->look.offset, &glass->look.bend, &glass->look.split, &glass->look.light, &glass->look.rim, &glass->look.edge})
        {
            o->set_callback(changed);
        }

        glass->look.degrade.set_callback(changed);
        glass->look.iterations.set_callback(changed);
        wf::get_core().connect(&on_pass);
        wf::get_core().connect(&on_mapped);
        for (auto& view : wf::get_core().get_all_views())
        {
            add(view);
        }

        again();
    }

    void fini() override
    {
        on_pass.disconnect();
        on_mapped.disconnect();
        for (auto& view : wf::get_core().get_all_views())
        {
            view->get_transformed_node()->rem_transformer<wf::scene::glass_node_t>();
        }

        panes.clear();
        glass = nullptr;
        again();
    }
};

DECLARE_WAYFIRE_PLUGIN(ashref_glass_t);
