/* Ashref OS: on a touchpad three fingers pushed up open the page with all applications, four spread the windows of this workspace
 * over the screen. Pulled down they close it again.
 *
 * Wayfire's own bindings know swipes on touchscreens only, and its vswipe takes the ones to the side. This plugin watches the
 * same gesture and acts once, as soon as it is clear that the fingers go up or down. The overview is Wayfire's own "scale", which
 * runs in the same program: it is called directly, without a detour through the desktop.
 */
#include <cmath>
#include <wayfire/core.hpp>
#include <wayfire/output.hpp>
#include <wayfire/plugin.hpp>
#include <wayfire/plugins/common/shared-core-data.hpp>
#include <wayfire/plugins/ipc/ipc-method-repository.hpp>
#include <wayfire/seat.hpp>
#include <wayfire/signal-definitions.hpp>
#include <wayfire/signal-provider.hpp>
#include <wayfire/nonstd/wlroots-full.hpp>

class ashref_swipe_t : public wf::plugin_interface_t
{
    static constexpr double ENOUGH = 45;       /* how far the fingers go before it counts */
    bool watching = false;
    uint32_t fingers = 0;
    wf::shared_data::ref_ptr_t<wf::ipc::method_repository_t> others;
    double x = 0, y = 0;

    wf::signal::connection_t<wf::input_event_signal<wlr_pointer_swipe_begin_event>> on_begin =
        [=] (wf::input_event_signal<wlr_pointer_swipe_begin_event> *ev)
    {
        fingers  = ev->event->fingers;
        watching = (fingers == 3) || (fingers == 4);
        x = y = 0;
    };

    wf::signal::connection_t<wf::input_event_signal<wlr_pointer_swipe_update_event>> on_update =
        [=] (wf::input_event_signal<wlr_pointer_swipe_update_event> *ev)
    {
        if (!watching)
        {
            return;
        }

        x += ev->event->dx;
        y += ev->event->dy;
        if (std::abs(x) > ENOUGH)
        {
            watching = false;                  /* to the side: that is for the workspaces */
        } else if ((std::abs(y) > ENOUGH) && (std::abs(y) > 1.6 * std::abs(x)))
        {
            watching = false;
            if (fingers == 4)
            {
                overview(y < 0);
                return;
            }

            wf::get_core().run(std::string("busctl --user call org.ashrefos.Shell /org/ashrefos/Shell org.ashrefos.Shell Do s ") + (y < 0 ? "apps-open" : "apps-close"));
        }
    };

    /* All windows of this workspace side by side, or back to where they were. */
    void overview(bool wanted)
    {
        auto output = wf::get_core().seat->get_active_output();
        if (output && (output->is_plugin_active("scale") != wanted))
        {
            others->call_method("scale/toggle", nlohmann::json::object());
        }
    }

  public:
    void init() override
    {
        wf::get_core().connect(&on_begin);
        wf::get_core().connect(&on_update);
    }
};

DECLARE_WAYFIRE_PLUGIN(ashref_swipe_t);
