/** @odoo-module **/

import { Component, onMounted, onWillUnmount } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardActionServiceProps } from "@web/webclient/actions/action_service";

export class GrandoraInvoiceDirectPrint extends Component {
    static template = "grandora_invoice_report.InvoiceDirectPrint";
    static props = { ...standardActionServiceProps };

    setup() {
        this.actionService = useService("action");
        this.iframe = null;
        onMounted(() => this.print());
        onWillUnmount(() => this.removeFrame());
    }

    get reportUrl() {
        return `/report/html/grandora_invoice_report.report_invoice_inkjet_print/${this.props.action.params.invoice_id}`;
    }

    print() {
        this.iframe = document.createElement("iframe");
        this.iframe.className = "o_grandora_invoice_direct_print";
        this.iframe.src = this.reportUrl;
        this.iframe.onload = () => {
            this.iframe.contentWindow.focus();
            this.iframe.contentWindow.print();
            this.removeFrame();
            this.actionService.restore();
        };
        document.body.appendChild(this.iframe);
    }

    removeFrame() {
        if (this.iframe) {
            this.iframe.remove();
            this.iframe = null;
        }
    }
}

registry.category("actions").add(
    "grandora_invoice_report.direct_print",
    GrandoraInvoiceDirectPrint
);
