import { Component, onWillStart, proxy, t, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { rpc } from "@web/core/network/rpc";
import { useService } from "@web/core/utils/hooks";
import { useChart } from "@web/core/utils/chart_hook";
import { _t } from "@web/core/l10n/translation";

const NAVY = "#142C3D";
const GOLD = "#C5A46D";
const MUTED = "#D9D5CC";

export class PropertyDashboard extends Component {
    static template = "property_rent_sale.Dashboard";

    props = useProps({
        action: t.any().optional(),
        actionId: t.any().optional(),
        updateActionState: t.any().optional(),
        className: t.any().optional(),
    });

    setup() {
        this.action = useService("action");
        this.state = proxy({ loading: true, error: null, data: null });
        this.revenueChart = useChart(() => this.revenueConfig());
        this.occupancyChart = useChart(() => this.occupancyConfig());
        onWillStart(() => this.load());
    }

    async load() {
        try {
            const data = await rpc("/property/dashboard/data", {});
            if (!data || !data.kpis) {
                throw new Error("empty dashboard response");
            }
            this.state.data = data;
        } catch (error) {
            this.state.error = _t("The dashboard could not be loaded. Please refresh the page.");
        } finally {
            this.state.loading = false;
        }
    }

    // ----- formatting -----
    money(value) {
        const d = this.state.data;
        return new Intl.NumberFormat(d.locale, {
            style: "currency", currency: d.currency, maximumFractionDigits: 0,
        }).format(value || 0);
    }

    monthLabel(key) {
        const [year, month] = key.split("-");
        return new Date(Number(year), Number(month) - 1, 1).toLocaleDateString(
            this.state.data.locale, { month: "short", year: "2-digit" });
    }

    timeAgo(sqlDate) {
        // Server dates are UTC strings: "YYYY-MM-DD HH:MM:SS".
        const then = new Date(sqlDate.replace(" ", "T") + "Z");
        if (Number.isNaN(then.getTime())) {
            return "";
        }
        const seconds = Math.round((then.getTime() - Date.now()) / 1000);
        const rtf = new Intl.RelativeTimeFormat(this.state.data.locale, { numeric: "auto" });
        const units = [["day", 86400], ["hour", 3600], ["minute", 60]];
        for (const [unit, size] of units) {
            if (Math.abs(seconds) >= size) {
                return rtf.format(Math.round(seconds / size), unit);
            }
        }
        return rtf.format(0, "minute");
    }

    // ----- navigation (clickable rows and links) -----
    openRecord(model, id) {
        this.action.doAction({
            type: "ir.actions.act_window", res_model: model, res_id: id,
            views: [[false, "form"]], target: "current",
        });
    }

    openList(model) {
        this.action.doAction({
            type: "ir.actions.act_window", res_model: model,
            views: [[false, "list"], [false, "form"]], target: "current",
        });
    }

    addProperty() {
        this.action.doAction({
            type: "ir.actions.act_window", res_model: "property.property",
            views: [[false, "form"]], target: "current",
        });
    }

    stateLabel(state) {
        return {
            available: _t("Available"), reserved: _t("Reserved"), rented: _t("Rented"),
            sold: _t("Sold"), unavailable: _t("Unavailable"),
        }[state] || state;
    }

    // ----- charts -----
    revenueConfig() {
        const d = this.state.data;
        const empty = !d;
        return {
            type: "line",
            data: {
                labels: empty ? [] : d.revenue.months.map((k) => this.monthLabel(k)),
                datasets: [
                    {
                        label: _t("Rent due"), data: empty ? [] : d.revenue.due,
                        borderColor: NAVY, backgroundColor: "rgba(20,44,61,0.08)",
                        fill: true, tension: 0.35, pointRadius: 2,
                    },
                    {
                        label: _t("Collected"), data: empty ? [] : d.revenue.collected,
                        borderColor: GOLD, backgroundColor: "rgba(197,164,109,0.10)",
                        fill: true, tension: 0.35, pointRadius: 2,
                    },
                ],
            },
            options: {
                responsive: true, maintainAspectRatio: false,
                interaction: { mode: "index", intersect: false },
                plugins: {
                    legend: { position: "bottom", labels: { boxWidth: 12 } },
                    tooltip: {
                        callbacks: {
                            label: (ctx) => `${ctx.dataset.label}: ${this.money(ctx.parsed.y)}`,
                        },
                    },
                },
                scales: {
                    y: { beginAtZero: true, ticks: { callback: (v) => this.money(v) } },
                },
            },
        };
    }

    occupancyConfig() {
        const d = this.state.data;
        const o = d ? d.occupancy : { occupied: 0, vacant: 0, other: 0 };
        return {
            type: "doughnut",
            data: {
                labels: [_t("Rented"), _t("Vacant"), _t("Other")],
                datasets: [{
                    data: [o.occupied, o.vacant, o.other],
                    backgroundColor: [NAVY, GOLD, MUTED],
                    borderWidth: 0,
                }],
            },
            options: {
                responsive: true, maintainAspectRatio: false, cutout: "68%",
                plugins: { legend: { display: false } },
            },
        };
    }
}

registry.category("actions").add("property_rent_sale_dashboard", PropertyDashboard);
