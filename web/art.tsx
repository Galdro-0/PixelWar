// Chaque sprite est dessiné sur une grille de 13 colonnes.
export const teams = [
  {
    id: "blue",
    name: "Azure",
    color: "#4089ff",
    light: "#e1ecff",
    icon: [
      "...##...##...",
      "..#oo###oo#..",
      ".#ooooooooo#.",
      ".#o++++oooo#.",
      "#oo#######oo#",
      "#o##ww#w###o#",
      "#o##ww#w###o#",
      ".#o#######o#.",
      ".##ooooooo##.",
      "..#oo###oo#..",
      "..###...###..",
    ],
  },
  {
    id: "red",
    name: "Crimson",
    color: "#ff5852",
    light: "#ffe5df",
    icon: [
      ".##.......##.",
      ".#o#.....#o#.",
      ".#oo#####oo#.",
      ".#oo++ooooo#.",
      "#ooooooooooo#",
      "#o##ooooo##o#",
      "#oww##o##wwo#",
      "#oww#ooo#wwo#",
      ".#ooooooooo#.",
      "..##ooooo##..",
      "....#####....",
    ],
  },
  {
    id: "green",
    name: "Emerald",
    color: "#48c980",
    light: "#ddf6e6",
    icon: [
      "....##.##....",
      "...#oo#oo#...",
      "....##o##....",
      "..###ooo###..",
      ".#o++oooooo#.",
      "#ooooooooooo#",
      "#oo##ooo##oo#",
      "#oo##ooo##oo#",
      "#oooo###oooo#",
      ".#ooooooooo#.",
      "..#########..",
    ],
  },
  {
    id: "yellow",
    name: "Solar",
    color: "#ffbf29",
    light: "#fff1be",
    icon: [
      "......#......",
      ".#...#o#...#.",
      ".##.#ooo#.##.",
      ".#o#ooooo#o#.",
      ".#oo+++oooo#.",
      ".#ooooooooo#.",
      "#oo##ooo##oo#",
      "#oo##ooo##oo#",
      ".#ooooooooo#.",
      "..##ooooo##..",
      "....#####....",
    ],
  },
];
const palette = (i: number): Record<string, string> => ({
  "#": "#182029",
  o: teams[i].color,
  "+": "#ffffff9e",
  w: "#fff",
});
export function Sprite({ i, size = 34 }: { i: number; size?: number }) {
  return (
    <svg
      width={size}
      height={(size * 11) / 13}
      viewBox="0 0 13 11"
      shapeRendering="crispEdges"
      aria-hidden
    >
      {teams[i].icon.map((r, y) =>
        [...r].map(
          (c, x) =>
            c !== "." && (
              <rect
                key={x}
                x={x}
                y={y}
                width="1"
                height="1"
                fill={palette(i)[c]}
              />
            ),
        ),
      )}
    </svg>
  );
}
// Décor de prépartie original, sans case attribuée. Dessin à résolution native 100 × 100.
export function landscape(c: CanvasRenderingContext2D) {
  const rect = (x: number, y: number, w: number, h: number, col: string) => {
    c.fillStyle = col;
    c.fillRect(Math.floor(x), Math.floor(y), w, h);
  };
  let seed = 12;
  const rand = (n: number) => {
    seed = (seed * 16807) % 2147483647;
    return Math.floor((n * seed) / 2147483647);
  };
  const dark = "#192138";
  rect(0, 0, 100, 100, "#80baff");
  ["#93c8ff", "#b4daff", "#cce5ff", "#ffe6c7"].forEach((v, i) =>
    rect(0, 14 + i * 8, 100, 8, v),
  );
  for (let y = -11; y <= 11; y++) {
    const w = Math.round(Math.sqrt(121 - y * y));
    rect(72 - w, 21 + y, 2 * w + 1, 1, y > 4 ? "#ffd76d" : "#fff49b");
  }
  for (const [x, y, w] of [
    [4, 14, 17],
    [20, 20, 13],
    [52, 9, 8],
    [78, 23, 18],
    [-7, 30, 18],
    [34, 30, 11],
    [58, 29, 15],
  ]) {
    rect(x, y, w, 2, "#fffbeb");
    rect(x + 3, y - 2, w - 5, 3, "#fffbeb");
    rect(x + 5, y - 4, Math.floor(w / 3), 3, "#fffbeb");
    rect(x + 2, y + 2, w, 1, "#dce5ff");
  }
  for (const [x, y] of [
    [41, 14],
    [47, 18],
    [36, 19],
    [88, 9],
  ]) {
    rect(x, y, 1, 1, dark);
    rect(x + 1, y + 1, 1, 1, dark);
    rect(x + 2, y, 1, 1, dark);
  }
  for (let i = 0; i < 2; i++)
    for (let x = 0; x < 100; x++) {
      let h =
        42 +
        7 * i +
        Math.round(
          5 * Math.sin(x * 0.18 + i * 3) + 4 * Math.cos(x * 0.08) + rand(3),
        );
      rect(x, h, 1, 25, i ? "#5481bb" : "#849cdf");
      if (!i) rect(x, h, 1, 3, "#b4bcfb");
    }
  rect(0, 60, 100, 40, "#56c9dc");
  for (let i = 0; i < 165; i++)
    rect(
      rand(100),
      61 + rand(39),
      1 + rand(6),
      1,
      i % 2 ? "#b0ecdc" : "#279fc4",
    );
  const cliff = (cx: number, y: number, w: number) => {
    for (let i = -w; i <= w; i++) {
      const x = cx + i,
        dy = y + Math.floor(5 * (i / w) ** 4),
        end = dy + 8 + rand(4);
      rect(x, dy, 1, 100, dark);
      rect(x, end, 1, 100, rand(4) ? "#504373" : "#6c5580");
      rect(x, dy + 1, 1, 4 + rand(4), "#218674");
      rect(x, dy + 1, 1, 4, "#62c66d");
      rect(x, dy, 1, 2, "#c6ed6a");
      if (rand(4) == 0) rect(x, dy - 1, 1, 2, "#92de69");
      if (rand(6) == 0) rect(x, dy + 2, 1, 1, "#fff594");
    }
  };
  cliff(0, 55, 18);
  cliff(100, 55, 18);
  const pine = (x: number, y: number, s: number) => {
    rect(x, y - s, 1, s, dark);
    for (let k = 0; k < s; k++) {
      let w = Math.floor(k * 0.33) + (k % 4 == 3 ? 1 : 0);
      rect(x - w, y - s + k - 2, w * 2 + 1, 1, "#15475a");
      rect(x - w, y - s + k - 2, w, 1, "#21776c");
    }
  };
  for (const x of [0, 5, 10, 88, 96, 100]) pine(x, 55, rand(8) + 8);
  // Tour centrale et bannière
  for (let y = 0; y < 10; y++)
    rect(50, 26 + y, 14 - (y % 4), 1, y >= 7 ? "#cd3d53" : "#ff5b57");
  rect(49, 24, 1, 23, dark);
  rect(48, 23, 3, 2, dark);
  rect(39, 42, 22, 23, dark);
  rect(40, 43, 20, 20, "#bebade");
  for (let i = 0; i < 4; i++) {
    const x = [32, 56, 42, 50][i],
      h = i < 2 ? 43 : 37,
      w = i < 2 ? 12 : 8;
    rect(x, h, w, 24, dark);
    rect(x + 1, h + 1, w - 2, 22, "#837fb2");
    rect(x + 1, h + 1, w - 5, 22, "#e6d7d4");
    for (let j = 0; j < w; j += 4) {
      rect(x + j, h - 2, 3, 3, dark);
      rect(x + j + 1, h - 1, 1, 2, "#e6d7d4");
    }
    rect(x + 3, h + 5, 2, 4, dark);
  }
  rect(44, 50, 12, 13, "#e6d7d4");
  rect(47, 54, 6, 10, dark);
  rect(48, 52, 4, 2, dark);
  cliff(50, 61, 23);
  cliff(9, 77, 31);
  cliff(92, 77, 31);
  for (const [x, y, i] of [
    [17, 66, 0],
    [70, 66, 1],
    [3, 44, 2],
    [85, 44, 3],
  ]) {
    teams[i].icon.forEach((row, j) =>
      [...row].forEach((a, k) => {
        if (a !== ".") rect(x + k, y + j, 1, 1, palette(i)[a]);
      }),
    );
  }
  for (const x of [1, 6, 36, 67, 91, 98]) pine(x, 82, rand(7) + 7);
  for (let x = 0; x < 100; x++) {
    const y = 92 + Math.round(3 * Math.sin(x * 0.23)) + rand(4);
    rect(x, y, 1, 16, "#183748");
    rect(x, y, 1, 3, "#22605c");
  }
}
