/* Ashref OS: windows stay where they are when they are taken by the title bar.
 *
 * GTK 4.18 sends xdg_toplevel.unset_fullscreen right before xdg_toplevel.move. Wayfire 0.9 answers every such request by
 * putting the window back to the last place it remembers from before a move, also when the window was not fullscreen at
 * all: from the second move on it jumped away from the pointer as soon as it was dragged, and a window that filled half the
 * screen grew to the whole one. This plugin says "done" to the request when there is nothing to leave.
 *
 * It also gives a tiled window its own size back (Super + Down). Wayfire's own key for that ends the whole desktop when no window has
 * the keyboard: its "grid" looks whether there is something, but not whether it is a window.
 *
 * And it holds a window to the smallest and largest size its program allows. Wayfire's "resize" asks for any size under the pointer;
 * a program that has a limit (Visual Studio Code: 400 x 270) answers with its own size, is asked again, answers again: the window went
 * back and forth between the two for as long as the edge was pulled.
 *
 * It has to come before "grid" in the list of plugins, which otherwise answers first (ashref.core.wfconfig).
 */
#include <algorithm>
#include <wayfire/core.hpp>
#include <wayfire/option-wrapper.hpp>
#include <wayfire/per-output-plugin.hpp>
#include <wayfire/seat.hpp>
#include <wayfire/window-manager.hpp>
#include <wayfire/output.hpp>
#include <wayfire/signal-definitions.hpp>
#include <wayfire/toplevel.hpp>
#include <wayfire/toplevel-view.hpp>
#include <wayfire/txn/transaction-manager.hpp>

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

    static int within(int size, int least, int most, int frame)
    {
        if ((most > 0) && (size > most + frame))
        {
            size = most + frame;
        }

        return (least > 0) ? std::max(size, least + frame) : size;
    }

    wf::signal::connection_t<wf::txn::new_transaction_signal> on_transaction =
        [=] (wf::txn::new_transaction_signal *ev)
    {
        for (auto& object : ev->tx->get_objects())
        {
            auto window = dynamic_cast<wf::toplevel_t*>(object.get());
            if (!window)
            {
                continue;
            }

            auto& next = window->pending();
            auto& box  = next.geometry;
            // 0 x 0 leaves the size to the program; one that fills the screen or a part of it takes what it is given.
            if (!next.mapped || next.fullscreen || next.tiled_edges || (box.width <= 0) || (box.height <= 0))
            {
                continue;
            }

            const auto least = window->get_min_size(), most = window->get_max_size();
            const int width  = within(box.width, least.width, most.width, next.margins.left + next.margins.right);
            const int height = within(box.height, least.height, most.height, next.margins.top + next.margins.bottom);
            // The edge that is not pulled stays where it is.
            if (next.gravity & WLR_EDGE_RIGHT)
            {
                box.x += box.width - width;
            }

            if (next.gravity & WLR_EDGE_BOTTOM)
            {
                box.y += box.height - height;
            }

            box.width  = width;
            box.height = height;
        }
    };

    wf::option_wrapper_t<wf::activatorbinding_t> restore{"ashref-steady/restore"};
    wf::activator_callback on_restore = [=] (const wf::activator_data_t&)
    {
        auto window = wf::toplevel_cast(wf::get_core().seat->get_active_view());
        if (!window || !window->is_mapped() || (window->get_output() != output))
        {
            return false;
        }

        wf::get_core().default_wm->tile_request(window, 0);
        return true;
    };

  public:
    void init() override
    {
        output->add_activator(restore, &on_restore);
        output->connect(&on_request);
        wf::get_core().tx_manager->connect(&on_transaction);
    }

    void fini() override
    {
        on_request.disconnect();
        on_transaction.disconnect();
        output->rem_binding(&on_restore);
    }
};

DECLARE_WAYFIRE_PLUGIN(wf::per_output_plugin_t<ashref_steady_t>);
