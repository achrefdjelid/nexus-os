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
#include <glm/ext/matrix_transform.hpp>
#include <wayfire/core.hpp>
#include <wayfire/geometry.hpp>
#include <wayfire/matcher.hpp>
#include <wayfire/opengl.hpp>
#include <wayfire/output.hpp>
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
uniform sampler2D picture;
varying highp vec2 uv;
void main() {
    vec4 sum = texture2D(picture, uv) * 4.0;
    sum += texture2D(picture, uv - hop);
    sum += texture2D(picture, uv + hop);
    sum += texture2D(picture, uv + vec2(hop.x, -hop.y));
    sum += texture2D(picture, uv - vec2(hop.x, -hop.y));
    gl_FragColor = sum / 8.0;
})";

static const char *up_fragment = R"(
#version 100
precision highp float;
uniform vec2 hop;
uniform sampler2D picture;
varying highp vec2 uv;
void main() {
    vec4 sum = texture2D(picture, uv + vec2(-hop.x * 2.0, 0.0));
    sum += texture2D(picture, uv + vec2(-hop.x, hop.y)) * 2.0;
    sum += texture2D(picture, uv + vec2(0.0, hop.y * 2.0));
    sum += texture2D(picture, uv + vec2(hop.x, hop.y)) * 2.0;
    sum += texture2D(picture, uv + vec2(hop.x * 2.0, 0.0));
    sum += texture2D(picture, uv + vec2(hop.x, -hop.y)) * 2.0;
    sum += texture2D(picture, uv + vec2(0.0, -hop.y * 2.0));
    sum += texture2D(picture, uv + vec2(-hop.x, -hop.y)) * 2.0;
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
float glass(vec2 at) { return smoothstep(0.11, 0.15, get_pixel(at).a); }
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
uniform sampler2D soft;
uniform sampler2D sharp;
uniform sampler2D shape;
varying highp vec2 uvpos;

vec2 place(vec2 at) { return (behind * vec4(at - 0.5, 0.0, 1.0)).xy + 0.5; }

void main()
{
    vec4 pane = get_pixel(uvpos);
    float inside = smoothstep(0.10, 0.15, pane.a);
    if (pane.a > 0.995 || inside <= 0.0) {
        gl_FragColor = pane;
        return;
    }
    float here = texture2D(shape, uvpos).r;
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
    vec3 clear_ = vec3(texture2D(sharp, r).r, texture2D(sharp, g).g, texture2D(sharp, b).b);
    vec3 milk = vec3(texture2D(soft, r).r, texture2D(soft, g).g, texture2D(soft, b).b);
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
    wf::framebuffer_t soft[2], sharp;
    wf::geometry_t taken{0, 0, 1, 1};
    OpenGL::program_t down, up, shape, blend;

    void pass(OpenGL::program_t& program, wf::framebuffer_t& in, wf::framebuffer_t& out, int w, int h, float offset, int from_w, int from_h,
        const wf::region_t *part)
    {
        w = std::max(w, 1);
        h = std::max(h, 1);
        out.allocate(w, h);
        out.bind();
        program.uniform2f("hop", offset * 0.5f / std::max(from_w, 1), offset * 0.5f / std::max(from_h, 1));
        GL_CALL(glBindTexture(GL_TEXTURE_2D, in.tex));
        if (!part)
        {
            GL_CALL(glDrawArrays(GL_TRIANGLE_FAN, 0, 4));
            return;
        }

        for (auto& b : *part)
        {
            out.scissor(wlr_box_from_pixman_box(b));
            GL_CALL(glDrawArrays(GL_TRIANGLE_FAN, 0, 4));
        }
    }

    /* Dual kawase: shrink, then grow again. The result is in fb[0]. */
    void blur(wf::framebuffer_t *fb, int w, int h, int times, float offset, const wf::region_t *part)
    {
        GL_CALL(glDisable(GL_BLEND));
        down.use(wf::TEXTURE_TYPE_RGBA);
        down.attrib_pointer("position", 2, 0, whole);
        for (int i = 0; i < times; i++)
        {
            wf::region_t some = part ? *part * (1.0 / (1 << i)) : wf::region_t{};
            pass(down, fb[i % 2], fb[1 - i % 2], w / (1 << i), h / (1 << i), offset, w / (1 << i), h / (1 << i), part ? &some : nullptr);
        }

        down.deactivate();
        up.use(wf::TEXTURE_TYPE_RGBA);
        up.attrib_pointer("position", 2, 0, whole);
        for (int i = times - 1; i >= 0; i--)
        {
            wf::region_t some = part ? *part * (1.0 / (1 << i)) : wf::region_t{};
            pass(up, fb[1 - i % 2], fb[i % 2], w / (1 << i), h / (1 << i), offset, w / (1 << i), h / (1 << i), part ? &some : nullptr);
        }

        up.deactivate();
        GL_CALL(glEnable(GL_BLEND));
        GL_CALL(glBlendFunc(GL_ONE, GL_ONE_MINUS_SRC_ALPHA));
        GL_CALL(glBindTexture(GL_TEXTURE_2D, 0));
    }

    static void copy(const wf::render_target_t& from, wf::framebuffer_t& to, wf::geometry_t box, int w, int h)
    {
        to.allocate(w, h);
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
        for (auto fb : {&soft[0], &soft[1], &sharp})
        {
            fb->release();
        }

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
        copy(target, soft[0], box, w, h);
        copy(target, sharp, box, box.width, box.height);
        blur(soft, w, h, look.iterations, look.offset, &part);
        OpenGL::render_end();
        taken = box;
    }

    /* The soft copy of the shape of a pane: mask[0]. */
    void outline(wf::texture_t pane, wlr_box box, float scale, wf::framebuffer_t *mask)
    {
        int w = std::max(1, int(box.width * scale / 4)), h = std::max(1, int(box.height * scale / 4));
        OpenGL::render_begin();
        mask[0].allocate(w, h);
        mask[0].bind();
        GL_CALL(glDisable(GL_BLEND));
        shape.use(pane.type);
        shape.attrib_pointer("position", 2, 0, whole);
        shape.attrib_pointer("uv_in", 2, 0, corners);
        shape.uniform2f("pixel", 1.0f / (box.width * scale), 1.0f / (box.height * scale));
        shape.set_active_texture(pane);
        GL_CALL(glDrawArrays(GL_TRIANGLE_FAN, 0, 4));
        shape.deactivate();
        blur(mask, w, h, 2, look.rim * scale, nullptr);
        OpenGL::render_end();
    }

    void render(wf::texture_t pane, wlr_box box, const wf::region_t& damage, const wf::render_target_t& target, wf::framebuffer_t *mask)
    {
        OpenGL::render_begin(target);
        blend.use(pane.type);
        const float at[] = {
            1.0f * box.x, 1.0f * box.y + box.height,
            1.0f * box.x + box.width, 1.0f * box.y + box.height,
            1.0f * box.x + box.width, 1.0f * box.y,
            1.0f * box.x, 1.0f * box.y,
        };
        blend.attrib_pointer("position", 2, 0, at);
        blend.attrib_pointer("uv_in", 2, 0, corners);

        /* what is behind was copied for the damaged part only: from places on the pane to places in that copy */
        auto view = target.framebuffer_box_from_geometry_box(box);
        glm::mat4 scale = glm::scale(glm::mat4(1.0), glm::vec3{1.0 * view.width / taken.width, 1.0 * view.height / taken.height, 1.0});
        auto cv = center(view), ct = center(taken);
        glm::mat4 shift = glm::translate(glm::mat4(1.0), glm::vec3{(cv.x - ct.x) / view.width, -(cv.y - ct.y) / view.height, 0.0});
        blend.uniformMatrix4f("behind", scale * shift * target.transform);
        blend.uniformMatrix4f("mvp", target.get_orthographic_projection());
        blend.uniform2f("pixel", 1.0f / box.width, 1.0f / box.height);
        blend.uniform2f("mask_dot", 1.0f / mask[0].viewport_width, 1.0f / mask[0].viewport_height);
        blend.uniform1i("soft", 1);
        blend.uniform1i("sharp", 2);
        blend.uniform1i("shape", 3);
        blend.uniform1f("sat", look.saturation);
        blend.uniform1f("bend", look.bend);
        blend.uniform1f("split", look.split);
        blend.uniform1f("light", look.light);
        blend.set_active_texture(pane);
        GLuint pictures[] = {soft[0].tex, sharp.tex, mask[0].tex};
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
    wf::framebuffer_t mask[2];

    struct saved_t
    {
        wf::framebuffer_t pixels;
        wf::region_t region;
        bool taken = false;
    };

    std::list<saved_t> saved;

    glass_node_t(std::function<glass_t*()> glass) : transformer_base_node_t(false), glass(glass)
    {}

    ~glass_node_t()
    {
        OpenGL::render_begin();
        for (auto& s : saved)
        {
            s.pixels.release();
        }

        mask[0].release();
        mask[1].release();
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

  public:
    using transformer_render_instance_t::transformer_render_instance_t;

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
        kept->pixels.allocate(target.viewport_width, target.viewport_height);
        kept->pixels.bind();
        GL_CALL(glBindFramebuffer(GL_READ_FRAMEBUFFER, target.fb));
        for (const auto& b : kept->region)
        {
            GL_CALL(glBlitFramebuffer(b.x1, target.viewport_height - b.y2, b.x2, target.viewport_height - b.y1, b.x1, b.y1, b.x2, b.y2,
                GL_COLOR_BUFFER_BIT, GL_LINEAR));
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
            glass->prepare(target, behind);
            glass->outline(pane, bbox, target.scale, self->mask);
            glass->render(pane, bbox, damage, target, self->mask);
        }

        OpenGL::render_begin(target);
        GL_CALL(glBindFramebuffer(GL_READ_FRAMEBUFFER, kept->pixels.fb));
        for (const auto& b : kept->region)
        {
            GL_CALL(glBlitFramebuffer(b.x1, b.y1, b.x2, b.y2, b.x1, target.viewport_height - b.y2, b.x2, target.viewport_height - b.y1,
                GL_COLOR_BUFFER_BIT, GL_LINEAR));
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
    wf::view_matcher_t of{"ashref-glass/views"};

    wf::signal::connection_t<wf::scene::render_pass_begin_signal> on_pass = [=] (wf::scene::render_pass_begin_signal *ev)
    {
        ev->damage.expand_edges(padding_for(ev->target, *glass));
        ev->damage &= ev->target.geometry;
    };

    wf::signal::connection_t<wf::view_mapped_signal> on_mapped = [=] (wf::view_mapped_signal *ev)
    {
        add(ev->view);
    };

    void add(wayfire_view view)
    {
        auto nodes = view->get_transformed_node();
        if (of.matches(view) && !nodes->get_transformer<wf::scene::glass_node_t>())
        {
            nodes->add_transformer(std::make_shared<wf::scene::glass_node_t>([=] () { return glass.get(); }), wf::TRANSFORMER_BLUR);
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
        for (auto o : {&glass->look.saturation, &glass->look.offset, &glass->look.bend, &glass->look.split, &glass->look.light, &glass->look.rim})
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

        glass = nullptr;
        again();
    }
};

DECLARE_WAYFIRE_PLUGIN(ashref_glass_t);
