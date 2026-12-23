/* Ashref OS: windows stay where they are when they are taken by the title bar.
 *
 * GTK 4.18 sends xdg_toplevel.unset_fullscreen right before xdg_toplevel.move. Wayfire 0.9 answers every such request by
 * putting the window back to the last place it remembers from before a move, also when the window was not fullscreen at
 * all: from the second move on it jumped away from the pointer as soon as it was dragged, and a window that filled half the
 * screen grew to the whole one. This plugin says "done" to the request when there is nothing to leave.
 *
 * It has to come before "grid" in the list of plugins, which otherwise answers first (ashref.core.wfconfig).
 */
#include <wayfire/per-output-plugin.hpp>
#include <wayfire/output.hpp>
#include <wayfire/signal-definitions.hpp>
#include <wayfire/toplevel.hpp>
#include <wayfire/toplevel-view.hpp>

class ashref_steady_t : public wf::per_output_plugin_instance_t
{
    wf::signal::connection_t<wf::view_fullscreen_request_signal> on_request =
        [=] (wf::view_fullscreen_request_signal *ev)
    {
        auto window = ev->view->toplevel();
        if (!ev->state && !window->current().fullscreen && !window->committed().fullscreen)
        {
            ev->carried_out = true;
        }
    };

  public:
    void init() override
    {
        output->connect(&on_request);
    }

    void fini() override
    {
        on_request.disconnect();
    }
};

DECLARE_WAYFIRE_PLUGIN(wf::per_output_plugin_t<ashref_steady_t>);
