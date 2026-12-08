// Task list for the HappyWan Task List node.
//
// This is a pure UI node: it has no sockets and never enters the ComfyUI
// execution queue, so it keeps refreshing and cancelling while a generation is
// running. All work happens over HTTP against the backend routes.
//
// Polling only touches this node's own DOM. It never calls setDirtyCanvas, so
// a 10 second refresh does not repaint the graph.

import { app } from "../../../scripts/app.js";

const NODE_NAME = "HappyWan_TaskList";
const POLL_MS = 10000;

const { api } = window.comfyAPI?.api ?? {};

const STATUS_COLORS = {
	PENDING: "#f59e0b",
	RUNNING: "#3b82f6",
	SUCCEEDED: "#10b981",
	FAILED: "#ef4444",
	CANCELED: "#6b7280",
	UNKNOWN: "#6b7280",
};

/** Build an element tree. Props starting with "on" become listeners. */
function el(tag, props = {}, children = []) {
	const node = document.createElement(tag);
	for (const [key, value] of Object.entries(props)) {
		if (key === "style" && typeof value === "object") {
			Object.assign(node.style, value);
		} else if (key.startsWith("on") && typeof value === "function") {
			node.addEventListener(key.slice(2).toLowerCase(), value);
		} else if (key === "className") {
			node.className = value;
		} else if (value !== undefined && value !== null) {
			node.setAttribute(key, value);
		}
	}
	for (const child of [].concat(children)) {
		if (child == null) continue;
		node.append(typeof child === "string" ? document.createTextNode(child) : child);
	}
	return node;
}

/** Fetch JSON from one of this package's backend routes. */
async function fetchJson(path, params = {}) {
	const query = new URLSearchParams();
	for (const [key, value] of Object.entries(params)) {
		if (value !== undefined && value !== null) query.set(key, String(value));
	}
	const url = query.toString() ? `${path}?${query}` : path;
	const response = await api.fetchApi(url);
	const payload = await response.json().catch(() => ({}));
	if (payload?.error) throw new Error(payload.error);
	if (!response.ok) throw new Error(`HTTP ${response.status}`);
	return payload;
}

/** Read a widget value from a node by name. */
function widgetValue(node, name, fallback = undefined) {
	const widget = node.widgets?.find((w) => w.name === name);
	return widget ? widget.value : fallback;
}

function badge(status) {
	return el(
		"span",
		{
			style: {
				background: STATUS_COLORS[status] || "#6b7280",
				color: "#fff",
				borderRadius: "4px",
				padding: "0 5px",
				fontSize: "10px",
				fontWeight: "600",
			},
		},
		status || "?"
	);
}

function buildTaskList(node) {
	const container = el("div", {
		className: "happywan-tasklist",
		style: { display: "flex", flexDirection: "column", gap: "6px", padding: "4px", width: "100%" },
	});

	const autoRefresh = el("input", { type: "checkbox" });
	const statusSelect = el("select", {}, [
		el("option", { value: "" }, "all"),
		el("option", { value: "PENDING" }, "PENDING"),
		el("option", { value: "RUNNING" }, "RUNNING"),
		el("option", { value: "SUCCEEDED" }, "SUCCEEDED"),
		el("option", { value: "FAILED" }, "FAILED"),
		el("option", { value: "CANCELED" }, "CANCELED"),
	]);
	const pageSizeSelect = el("select", {}, [
		el("option", { value: "10" }, "10"),
		el("option", { value: "20", selected: "" }, "20"),
		el("option", { value: "50" }, "50"),
		el("option", { value: "100" }, "100"),
	]);

	const refreshButton = el("button", { type: "button" }, "Refresh");
	const prevButton = el("button", { type: "button" }, "Prev");
	const nextButton = el("button", { type: "button" }, "Next");
	const pageLabel = el("span", { style: { fontSize: "11px", color: "#aaa" } }, "1 / 1");
	const status = el("div", { style: { fontSize: "11px", color: "#aaa", minHeight: "14px" } });
	const list = el("div", {
		style: {
			display: "flex",
			flexDirection: "column",
			gap: "6px",
			maxHeight: "420px",
			overflowY: "auto",
			overflowX: "hidden",
			contain: "paint",
		},
	});

	const toolbar = el("div", { style: { display: "flex", gap: "6px", alignItems: "center", flexWrap: "wrap" } }, [
		refreshButton,
		el("label", { style: { display: "flex", gap: "4px", alignItems: "center", fontSize: "11px" } }, [
			autoRefresh,
			"auto 10s",
		]),
		el("label", { style: { display: "flex", gap: "4px", alignItems: "center", fontSize: "11px" } }, ["status", statusSelect]),
		el("label", { style: { display: "flex", gap: "4px", alignItems: "center", fontSize: "11px" } }, ["size", pageSizeSelect]),
	]);

	const pager = el("div", {
		style: { display: "flex", gap: "6px", alignItems: "center", fontSize: "11px", position: "relative", zIndex: 1 },
	}, [prevButton, pageLabel, nextButton]);

	container.append(toolbar, status, list, pager);

	async function copyId(taskId) {
		try {
			await navigator.clipboard.writeText(taskId);
			status.textContent = `Copied ${taskId}`;
		} catch (error) {
			status.textContent = `Copy failed: ${taskId}`;
		}
	}

	async function cancelTask(taskId, rowStatus) {
		rowStatus.textContent = "Cancelling…";
		try {
			await fetchJson(`/happywan/tasks/${encodeURIComponent(taskId)}/cancel`, {
				api_key_name: widgetValue(node, "api_key_name", ""),
			});
			status.textContent = `Cancelled ${taskId}`;
		} catch (error) {
			status.textContent = `Cancel failed: ${error.message}`;
		}
		// Refresh immediately so the row reflects the new state.
		await refresh();
	}

	function renderCard(task) {
		const taskId = task.task_id || "";
		const rowStatus = el("span", { style: { fontSize: "10px", color: "#f59e0b" } });
		const actions = el("div", { style: { display: "flex", gap: "6px", alignItems: "center" } });

		const idLine = el(
			"div",
			{
				style: { fontSize: "11px", cursor: "pointer", textDecoration: "underline dotted" },
				title: "Click to copy the task id",
				onclick: () => copyId(taskId),
			},
			taskId
		);

		// The API only allows cancelling a task that is still queued.
		if (task.status === "PENDING") {
			const cancelButton = el("button", { type: "button" }, "Cancel");
			cancelButton.addEventListener("click", (event) => {
				event.stopPropagation();
				cancelTask(taskId, rowStatus);
			});
			actions.append(cancelButton);
		}
		actions.append(rowStatus);

		const details = el("div", {
			style: {
				display: "flex",
				flexDirection: "column",
				gap: "1px",
				overflow: "hidden",
				justifyContent: "center",
				flex: "1 1 auto",
			},
		}, [
			el("div", { style: { display: "flex", gap: "6px", alignItems: "center" } }, [badge(task.status), idLine]),
			el("div", { style: { fontSize: "10px", color: "#999" } }, task.model_name || ""),
			el("div", { style: { fontSize: "10px", color: "#777" } }, task.gmt_create
				? new Date(task.gmt_create).toLocaleString()
				: ""),
			actions,
		]);

		return el(
			"div",
			{
				style: {
					display: "flex",
					gap: "8px",
					padding: "6px",
					border: "1px solid #2a2a2a",
					borderRadius: "4px",
					alignItems: "stretch",
				},
			},
			details
		);
	}

	// Current page, clamped to the page count the backend reports.
	let pageNum = 1;
	let pageCount = 1;

	function updatePager() {
		pageLabel.textContent = `${pageNum} / ${pageCount}`;
		prevButton.disabled = pageNum <= 1;
		nextButton.disabled = pageNum >= pageCount;
	}

	async function refresh() {
		status.textContent = "Loading tasks…";
		try {
			const payload = await fetchJson("/happywan/tasks", {
				api_key_name: widgetValue(node, "api_key_name", ""),
				status: statusSelect.value,
				page_no: pageNum,
				page_size: pageSizeSelect.value,
			});
			const items = payload.data || [];
			const total = payload.total ?? items.length;
			const size = Number(pageSizeSelect.value) || 20;
			pageCount = Math.max(1, Math.ceil(total / size));
			// The task list shrinks as old tasks expire, so a page can vanish
			// while it is being viewed. Fall back to the last real page.
			if (pageNum > pageCount) {
				pageNum = pageCount;
				updatePager();
				await refresh();
				return;
			}
			list.replaceChildren(...items.map(renderCard));
			if (!items.length) {
				list.append(el("div", { style: { fontSize: "12px", color: "#888", padding: "6px" } }, "No tasks found."));
			}
			updatePager();
			status.textContent = `${items.length} of ${total} tasks.`;
		} catch (error) {
			status.textContent = `Task list failed: ${error.message}`;
		}
	}

	let timer = null;

	function stopPolling() {
		if (timer) clearInterval(timer);
		timer = null;
	}

	function startPolling() {
		stopPolling();
		timer = setInterval(() => {
			// Skip work while the tab is in the background.
			if (document.hidden) return;
			refresh();
		}, POLL_MS);
	}

	refreshButton.addEventListener("click", () => refresh());
	statusSelect.addEventListener("change", () => {
		pageNum = 1;
		refresh();
	});
	pageSizeSelect.addEventListener("change", () => {
		pageNum = 1;
		refresh();
	});
	prevButton.addEventListener("click", () => {
		if (pageNum <= 1) return;
		pageNum -= 1;
		refresh();
	});
	nextButton.addEventListener("click", () => {
		if (pageNum >= pageCount) return;
		pageNum += 1;
		refresh();
	});
	autoRefresh.addEventListener("change", () => {
		if (autoRefresh.checked) startPolling();
		else stopPolling();
	});

	node.happywanStopPolling = stopPolling;
	node.happywanRefresh = refresh;

	refresh();
	return container;
}

app.registerExtension({
	name: "happywan.tasklist",
	async beforeRegisterNodeDef(nodeType, nodeData) {
		if (nodeData.name !== NODE_NAME) return;

		const originalCreated = nodeType.prototype.onNodeCreated;
		nodeType.prototype.onNodeCreated = function () {
			const result = originalCreated?.apply(this, arguments);
			this.addDOMWidget("happywan_tasklist", "div", buildTaskList(this), { serialize: false });
			return result;
		};

		const originalRemoved = nodeType.prototype.onNodeRemoved;
		nodeType.prototype.onNodeRemoved = function () {
			this.happywanStopPolling?.();
			return originalRemoved?.apply(this, arguments);
		};
	},
});
