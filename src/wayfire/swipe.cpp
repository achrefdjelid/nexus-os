/* Ashref OS: three or four fingers pushed up on a touchpad open the page with all applications, pulled down they close it.
 *
 * Wayfire's own bindings know swipes on touchscreens only, and its vswipe takes the ones to the side. This plugin watches the
 * same gesture and calls the desktop once, as soon as it is clear that the fingers go up or down.
 */
#include <cmath>
#include <wayfire/core.hpp>
#include <wayfire/plugin.hpp>
#include <wayfire/signal-definitions.hpp>
#include <wayfire/signal-provider.hpp>
#include <wayfire/nonstd/wlroots-full.hpp>

class ashref_swipe_t : public wf::plugin_interface_t
{
    static constexpr double ENOUGH = 70;       /* how far the fingers go before it counts */
    bool watching = false;
    double x = 0, y = 0;

    wf::signal::connection_t<wf::input_event_signal<wlr_pointer_swipe_begin_event>> on_begin =
        [=] (wf::input_event_signal<wlr_pointer_swipe_begin_event> *ev)
    {
        watching = (ev->event->fingers == 3) || (ev->event->fingers == 4);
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
            wf::get_core().run(std::string("busctl --user call org.ashrefos.Shell /org/ashrefos/Shell org.ashrefos.Shell Do s ") + (y < 0 ? "apps-open" : "apps-close"));
        }
    };

  public:
    void init() override
    {
        wf::get_core().connect(&on_begin);
        wf::get_core().connect(&on_update);
    }
};

DECLARE_WAYFIRE_PLUGIN(ashref_swipe_t);
