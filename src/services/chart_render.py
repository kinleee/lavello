"""Renders the dashboard as a PNG image (matplotlib) so it can be sent to a Telegram channel.

The `/dashboard` command calls this. The charts are still illustrative for now —
the user will change them later; these are the same metrics coming from stats_service.
"""
from __future__ import annotations

import asyncio
import io

import matplotlib

matplotlib.use("Agg")  # headless (server) mode — no browser needed
import matplotlib.pyplot as plt


async def render_dashboard(board_name: str, stats: dict) -> bytes:
    """Runs the synchronous matplotlib work in a separate thread so the event loop isn't blocked."""
    return await asyncio.to_thread(_render, board_name, stats)


def _render(board_name: str, stats: dict) -> bytes:
    summary = stats["summary"]
    throughput = stats["throughput"]
    bottleneck = stats["bottleneck"]
    workload = stats["workload"]

    fig, axes = plt.subplots(2, 2, figsize=(12, 8))
    fig.suptitle(
        f"{board_name} — Analytics  |  "
        f"Total: {summary['total']}   Completed: {summary['completed']}   "
        f"Overdue: {summary['overdue']}   Avg cycle: {stats.get('cycle_time_hours') or '—'} h",
        fontsize=13, fontweight="bold",
    )

    # 1) Distribution by column (pie)
    ax = axes[0][0]
    labels = [x["list"] for x in summary["per_list"]]
    counts = [x["count"] for x in summary["per_list"]]
    if sum(counts) > 0:
        ax.pie(counts, labels=labels, autopct="%1.0f%%", startangle=90)
    else:
        ax.text(0.5, 0.5, "No cards", ha="center", va="center")
    ax.set_title("Cards by column")

    # 2) Throughput (line)
    ax = axes[0][1]
    if throughput:
        ax.plot([x["day"] for x in throughput], [x["count"] for x in throughput], marker="o")
        ax.tick_params(axis="x", rotation=45, labelsize=8)
    else:
        ax.text(0.5, 0.5, "No data", ha="center", va="center")
    ax.set_title("Completed per day (throughput)")

    # 3) Bottleneck (bar)
    ax = axes[1][0]
    if bottleneck:
        ax.bar([x["list"] for x in bottleneck], [x["avg_hours"] for x in bottleneck], color="#e67e22")
        ax.tick_params(axis="x", rotation=20, labelsize=8)
        ax.set_ylabel("hours")
    else:
        ax.text(0.5, 0.5, "No data", ha="center", va="center")
    ax.set_title("Bottleneck — avg time in column")

    # 4) Workload (barh)
    ax = axes[1][1]
    if workload:
        ax.barh([x["user"] for x in workload], [x["open_cards"] for x in workload], color="#2980b9")
        ax.set_xlabel("open cards")
    else:
        ax.text(0.5, 0.5, "No data", ha="center", va="center")
    ax.set_title("Workload")

    fig.tight_layout(rect=[0, 0, 1, 0.95])

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=110)
    plt.close(fig)
    buf.seek(0)
    return buf.getvalue()
