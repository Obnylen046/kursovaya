
import matplotlib.pyplot as plt

plt.rcParams["font.family"] = "Times New Roman"
plt.rcParams["font.size"] = 12

fig, ax = plt.subplots(figsize=(10, 4))

ax.hlines([1, 0], 0, 450, color="black", linewidth=1)

ax.barh(
    1, 128, left=20, height=0.16,
    color="lightgray", edgecolor="black"
)

ax.barh(
    0, 200, left=20, height=0.16,
    color="lightgray", edgecolor="black"
)

events = [
    (20, 1, "Нажатие", (0, 18)),
    (148, 1, "Отпускание", (0, 23)),
    (180, 1, "Принято", (0, -23)),
    (420, 1, "Принято", (0, 18)),

    (20, 0, "Нажатие", (0, 18)),
    (180, 0, "Подавлено", (0, 23)),
    (220, 0, "Тайм-аут", (0, -23)),
    (420, 0, "Принято", (0, 18))
]

for x, y, label, offset in events:
    ax.plot(x, y, "ko", markersize=5)

    ax.annotate(
        label,
        xy=(x, y),
        xytext=offset,
        textcoords="offset points",
        ha="center",
        fontsize=11,
        arrowprops=dict(
            arrowstyle="-",
            color="black",
            lw=0.7,
            connectionstyle="arc3,rad=0",
            relpos=(0.5, 0.5)
        )
    )

ax.set_yticks([0, 1])
ax.set_yticklabels([
    "Без отпускания",
    "С отпусканием"
])

ax.set_xticks([20, 148, 180, 220, 420])
ax.set_xlabel("Модельное время, мс")

ax.set_xlim(0, 450)
ax.set_ylim(-0.45, 1.5)

ax.grid(axis="x", linestyle="--", alpha=0.3)

for spine in ["top", "right", "left"]:
    ax.spines[spine].set_visible(False)

ax.tick_params(axis="y", length=0)
from matplotlib.patches import Patch

ax.legend(
    handles=[
        Patch(
            facecolor="lightgray",
            edgecolor="black",
            label="Начальный интервал блокировки"
        )
    ],
    loc="upper center",
    frameon=False,
    fontsize=11
)
plt.tight_layout()
plt.savefig("figure8.png", dpi=300)
plt.savefig("figure8.svg")
plt.show()
