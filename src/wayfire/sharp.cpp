/* Ashref OS: windows, menus and bars stay sharp at 125 %, 150 %, 175 % and every other scale that is no whole number.
 *
 * Wayfire 0.9 stretches the picture of a surface over its logical box, which at such a scale begins and ends between two dots of the display
 * (see snap.hpp): everything on the screen was a little soft. Here the picture is laid onto whole dots instead, as many as it has.
 *
 * Wayfire offers no place to step in where a surface is drawn, so the entry for "make what draws this node" in the table of
 * wlr_surface_node_t is led to a function of our own. That one lets Wayfire make its instance as ever and puts a second around it, which hands
 * on everything but the drawing. The entry is only touched when it holds what is expected; otherwise nothing is changed and the picture is as
 * soft as Wayfire makes it. The page of the table is writable for that moment only.
 */
#include <cstring>
#include <dlfcn.h>
#include <sys/mman.h>
#include <unistd.h>
#include <wayfire/core.hpp>
#include <wayfire/output.hpp>
#include <wayfire/output-layout.hpp>
#include <wayfire/plugin.hpp>
#include <wayfire/scene-operations.hpp>
#include <wayfire/util/log.hpp>
#include <wayfire/view.hpp>
#include "snap.hpp"

using namespace wf::scene;
using make_t = void (*)(wlr_surface_node_t*, std::vector<render_instance_uptr>&, damage_callback, wf::output_t*);
static make_t original = nullptr;

class sharp_instance_t : public render_instance_t
{
    std::shared_ptr<wlr_surface_node_t> node;
    render_instance_uptr inner;

  public:
    sharp_instance_t(std::shared_ptr<wlr_surface_node_t> node, render_instance_uptr inner) : node(node), inner(std::move(inner))
    {}

    void schedule_instructions(std::vector<render_instruction_t>& instructions, const wf::render_target_t& target, wf::region_t& damage) override
    {
        const auto before = instructions.size();
        inner->schedule_instructions(instructions, target, damage);
        for (auto i = before; i < instructions.size(); i++)
        {
            if (instructions[i].instance == inner.get())
            {
                instructions[i].instance = this;
            }
        }
    }

    void render(const wf::render_target_t& target, const wf::region_t& region) override
    {
        const auto size    = snap::size_of(node.get());
        const auto texture = node->to_texture();
        if (snap::whole(target.scale) || (size.width <= 0) || !texture)
        {
            inner->render(target, region);
            return;
        }

        const auto place = snap::place(target, node->get_bounding_box(), size);
        OpenGL::render_begin(target);
        OpenGL::render_transformed_texture(*texture, place.at, {}, target.get_orthographic_projection(), glm::vec4(1.f), OpenGL::RENDER_FLAG_CACHED);
        for (const auto& box : region)
        {
            target.logic_scissor(wlr_box_from_pixman_box(box));
            OpenGL::draw_cached();
        }

        OpenGL::clear_cached();
        OpenGL::render_end();
    }

    void presentation_feedback(wf::output_t *output) override
    {
        inner->presentation_feedback(output);
    }

    direct_scanout try_scanout(wf::output_t *output) override
    {
        return inner->try_scanout(output);
    }

    void compute_visibility(wf::output_t *output, wf::region_t& visible) override
    {
        inner->compute_visibility(output, visible);
    }
};

static void make(wlr_surface_node_t *node, std::vector<render_instance_uptr>& instances, damage_callback push, wf::output_t *shown_on)
{
    /* Laid onto whole dots, the picture lies up to half a dot beside its logical box. */
    auto wider = [push] (wf::region_t region)
    {
        for (auto& output : wf::get_core().output_layout->get_outputs())
        {
            if (!snap::whole(output->handle->scale))
            {
                region.expand_edges(1);
                break;
            }
        }

        push(region);
    };
    const auto before = instances.size();
    original(node, instances, wider, shown_on);
    auto shared = std::dynamic_pointer_cast<wlr_surface_node_t>(node->shared_from_this());
    for (auto i = before; i < instances.size(); i++)
    {
        instances[i] = std::make_unique<sharp_instance_t>(shared, std::move(instances[i]));
    }
}

class ashref_sharp_t : public wf::plugin_interface_t
{
    static bool lead()
    {
        /* A pointer to a virtual member holds one more than the distance of its entry from the start of the table (Itanium C++ ABI). */
        auto member = &wlr_surface_node_t::gen_render_instances;
        uintptr_t distance;
        std::memcpy(&distance, &member, sizeof(distance));
        auto table = static_cast<char*>(dlsym(RTLD_DEFAULT, "_ZTVN2wf5scene18wlr_surface_node_tE"));
        if (!table || !(distance & 1))
        {
            return false;
        }

        auto entry = reinterpret_cast<void**>(table + 2 * sizeof(void*) + distance - 1);
        Dl_info known{};
        if (!dladdr(*entry, &known) || !known.dli_sname || (known.dli_saddr != *entry) ||
            !std::strstr(known.dli_sname, "18wlr_surface_node_t20gen_render_instances"))
        {
            return false;
        }

        const uintptr_t size = sysconf(_SC_PAGESIZE), page = reinterpret_cast<uintptr_t>(entry) & ~(size - 1);
        if (mprotect(reinterpret_cast<void*>(page), size, PROT_READ | PROT_WRITE))
        {
            return false;
        }

        original = reinterpret_cast<make_t>(*entry);
        *entry   = reinterpret_cast<void*>(&make);
        mprotect(reinterpret_cast<void*>(page), size, PROT_READ);
        return true;
    }

  public:
    void init() override
    {
        if (original || !lead())
        {
            LOGW("ashref-sharp: surfaces are drawn by Wayfire itself");
            return;
        }

        LOGI("ashref-sharp: surfaces are laid onto whole dots");
        for (auto& view : wf::get_core().get_all_views())
        {
            wf::scene::update(view->get_surface_root_node(), update_flag::CHILDREN_LIST);
        }

        wf::scene::damage_node(wf::get_core().scene(), wf::get_core().scene()->get_bounding_box());
    }

    /* What draws the surfaces is ours from now on. */
    bool is_unloadable() override
    {
        return false;
    }
};

DECLARE_WAYFIRE_PLUGIN(ashref_sharp_t);
