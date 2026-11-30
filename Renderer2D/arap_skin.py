"""As-rigid-as-possible bending of a flat mesh by moving a few pinned points.

The method is the published one of Takeo Igarashi and Yuki Igarashi, "Implementing As-Rigid-As-Possible Shape
Manipulation and Surface Flattening", Journal of Graphics, GPU, and Game Tools 14(1), 2009 - the same method Meta's
AnimatedDrawings (MIT licence) uses for its characters. This file is written for this studio from the paper; it is
plain linear algebra (numpy + scipy), reads and writes no files and asks no AI.

The idea: a mesh of points joined by edges, and some pins (here: the joints of a character). When the pins are moved,
new places for all points are found such that every edge keeps its LENGTH as well as it can while it may turn freely.
Two solves:
  1. every edge may turn AND stretch - a linear problem; from its answer the turn of each edge is read;
  2. the old edges, turned by those angles but at their old length, are what the new edges must match - a second
     linear problem, separately for x and for y.
Both systems depend only on the mesh and on where the pins sit in it, so they are factorised once (ArapSkin.__init__)
and each new pose costs three back-substitutions (ArapSkin.solve)."""
import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla


class ArapSkin:
    def __init__(self, pins, triangles, vertices, weight=1000.0):
        """pins [P,2]: where the pins are at rest; triangles [T,3]: point numbers; vertices [N,2]: points at rest."""
        v = np.asarray(vertices, dtype=np.float64)
        tris = np.asarray(triangles, dtype=np.int64)
        n = len(v)
        self.n, self.w = n, float(weight)

        # the edges (each once) and, for every point, the points it shares a triangle with
        edges = set()
        nbrs = [set() for _ in range(n)]
        for a, b, c in tris:
            for i, j in ((a, b), (b, c), (c, a)):
                edges.add((min(i, j), max(i, j)))
            nbrs[a].update((b, c))
            nbrs[b].update((c, a))
            nbrs[c].update((a, b))
        self.edges = np.array(sorted(edges), dtype=np.int64)
        m = len(self.edges)
        self.m = m
        self.e0 = v[self.edges[:, 1]] - v[self.edges[:, 0]]            # the edges at rest

        # each pin as a mix of the three corners of the triangle it lies in (or the nearest point, when it lies outside)
        self.pin_rows = []
        for px, py in np.asarray(pins, dtype=np.float64):
            a, b, c = v[tris[:, 0]], v[tris[:, 1]], v[tris[:, 2]]
            d = (b[:, 1] - c[:, 1]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 1] - c[:, 1])
            d = np.where(np.abs(d) < 1e-12, 1e-12, d)
            l1 = ((b[:, 1] - c[:, 1]) * (px - c[:, 0]) + (c[:, 0] - b[:, 0]) * (py - c[:, 1])) / d
            l2 = ((c[:, 1] - a[:, 1]) * (px - c[:, 0]) + (a[:, 0] - c[:, 0]) * (py - c[:, 1])) / d
            l3 = 1.0 - l1 - l2
            inside = np.where((l1 >= -1e-9) & (l2 >= -1e-9) & (l3 >= -1e-9))[0]
            if len(inside):
                t = inside[0]
                self.pin_rows.append([(int(tris[t, 0]), float(l1[t])), (int(tris[t, 1]), float(l2[t])), (int(tris[t, 2]), float(l3[t]))])
            else:
                near = int(np.argmin((v[:, 0] - px) ** 2 + (v[:, 1] - py) ** 2))
                self.pin_rows.append([(near, 1.0)])
        p = len(self.pin_rows)
        self.p = p

        # ---- solve 1: edges may turn and stretch. Unknowns: x0, y0, x1, y1, ... (2n)
        r1, c1, d1 = [], [], []          # A1
        rg, cg, dg = [], [], []          # G: from the new points, the (cos, sin)-like pair of every edge's turn
        eye2 = np.identity(2)
        for k, (i, j) in enumerate(self.edges):
            around = [i, j] + sorted(nbrs[i] & nbrs[j])                 # the edge's two ends and the 1-2 points opposite it
            q = len(around)
            rel = v[around[1:]] - v[i]
            gk = np.empty((2 * (q - 1), 2))
            gk[0::2, 0], gk[0::2, 1] = rel[:, 0], rel[:, 1]
            gk[1::2, 0], gk[1::2, 1] = rel[:, 1], -rel[:, 0]
            gplus = np.linalg.solve(gk.T @ gk + 1e-12 * eye2, gk.T)     # (2, 2(q-1))
            diff = np.hstack([np.tile(-eye2, (q - 1, 1)), np.identity(2 * (q - 1))])   # stacked points -> (point - end i)
            g = gplus @ diff                                           # (2, 2q)
            ex, ey = self.e0[k]
            h = np.array([[ex, ey], [ey, -ex]]) @ g                    # the edge as that turn would make it
            row = np.zeros((2, 2 * q))
            row[:, 0:2] -= eye2                                        # - end i
            row[:, 2:4] += eye2                                        # + end j
            row -= h
            for o, vid in enumerate(around):
                for rr in range(2):
                    for cc in range(2):
                        r1.append(2 * k + rr)
                        c1.append(2 * vid + cc)
                        d1.append(row[rr, 2 * o + cc])
                        rg.append(2 * k + rr)
                        cg.append(2 * vid + cc)
                        dg.append(g[rr, 2 * o + cc])
        for pi, mix in enumerate(self.pin_rows):
            for vid, wt in mix:
                for cc in range(2):
                    r1.append(2 * m + 2 * pi + cc)
                    c1.append(2 * vid + cc)
                    d1.append(self.w * wt)
        a1 = sp.csc_matrix((d1, (r1, c1)), shape=(2 * (m + p), 2 * n))
        self.a1t = a1.T.tocsc()
        self.lu1 = spla.splu((self.a1t @ a1 + 1e-9 * sp.identity(2 * n)).tocsc())
        self.g = sp.csr_matrix((dg, (rg, cg)), shape=(2 * m, 2 * n))

        # ---- solve 2: edges keep their length. Unknowns: one coordinate of every point (n), solved for x and for y
        r2 = list(np.repeat(np.arange(m), 2))
        c2 = list(self.edges.reshape(-1))
        d2 = [-1.0, 1.0] * m
        for pi, mix in enumerate(self.pin_rows):
            for vid, wt in mix:
                r2.append(m + pi)
                c2.append(vid)
                d2.append(self.w * wt)
        a2 = sp.csc_matrix((d2, (r2, c2)), shape=(m + p, n))
        self.a2t = a2.T.tocsc()
        self.lu2 = spla.splu((self.a2t @ a2 + 1e-9 * sp.identity(n)).tocsc())

    def solve(self, pins):
        """pins [P,2]: where the pins are now (same order as at rest) -> [N,2] the points of the bent mesh."""
        pins = np.asarray(pins, dtype=np.float64)
        b1 = np.concatenate([np.zeros(2 * self.m), self.w * pins.reshape(-1)])
        v1 = self.lu1.solve(self.a1t @ b1)
        turn = (self.g @ v1).reshape(-1, 2)                             # per edge: (c, s), not yet of length 1
        norm = np.sqrt((turn ** 2).sum(axis=1))
        norm[norm < 1e-12] = 1.0
        c, s = turn[:, 0] / norm, turn[:, 1] / norm
        ex, ey = self.e0[:, 0], self.e0[:, 1]
        want = np.stack([c * ex + s * ey, -s * ex + c * ey], axis=1)     # the old edges, turned, at their old length
        out = np.empty((self.n, 2))
        for d in range(2):
            out[:, d] = self.lu2.solve(self.a2t @ np.concatenate([want[:, d], self.w * pins[:, d]]))
        return out
