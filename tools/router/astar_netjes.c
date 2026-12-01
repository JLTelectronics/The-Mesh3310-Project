/* A* met richting in de toestand, voor tools/netjes.py (via ctypes).
 *
 * Toestand = (laag, cel, laatste richting); richting 0..7 rond (O, ZO, Z, ZW, W, NW, N, NO), 8 = geen (start of
 * net na een via). Kosten: per laag per richting een stapprijs (voorkeursrichting goedkoop), een bochtprijs per
 * 45 graden draai, een viaprijs en een extra kostenkaart per laag (bv. duur als je niet langs ander koper loopt:
 * zo gaan sporen in bundels naast elkaar liggen).
 *
 *   cc -O3 -shared -o astar_netjes.so astar_netjes.c
 */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>

typedef struct { float f; uint32_t s; } Item;
typedef struct { Item *a; int64_t n, cap; } Heap;

static int push(Heap *h, float f, uint32_t s) {
    if (h->n == h->cap) {
        int64_t nc = h->cap ? h->cap * 2 : 1 << 16;
        Item *na = realloc(h->a, nc * sizeof(Item));
        if (!na) return -1;
        h->a = na; h->cap = nc;
    }
    int64_t i = h->n++;
    while (i > 0) {
        int64_t p = (i - 1) / 2;
        if (h->a[p].f <= f) break;
        h->a[i] = h->a[p]; i = p;
    }
    h->a[i].f = f; h->a[i].s = s;
    return 0;
}

static Item pop(Heap *h) {
    Item top = h->a[0], last = h->a[--h->n];
    int64_t i = 0;
    for (;;) {
        int64_t l = 2 * i + 1, r = l + 1, m = i;
        float fm = last.f;
        if (l < h->n && h->a[l].f < fm) { m = l; fm = h->a[l].f; }
        if (r < h->n && h->a[r].f < fm) { m = r; }
        if (m == i) break;
        h->a[i] = h->a[m]; i = m;
    }
    if (h->n) h->a[i] = last;
    return top;
}

static const int DX[8] = {1, 1, 0, -1, -1, -1, 0, 1};
static const int DY[8] = {0, 1, 1, 1, 0, -1, -1, -1};

/* vrij: nl*N (1 = hartlijn mag hier), via_ok: N, extra: nl*N of NULL, vkost: N of NULL (anders viakost),
 * stap: nl*8 (prijs per stap, schuin al inclusief wortel 2), draai[5]: prijs voor 0/45/90/135/180 graden,
 * h: N (ondergrens restkosten), bron: lijst toestanden laag*N+cel, doel: N (0 = geen, anders eilandnummer;
 * geldt op lagen waar doel_laag het bit heeft), pad_uit: ruimte voor maxpad (laag*N+cel), terug: aantal of -1. */
int64_t zoek(int nx, int ny, int nl, const uint8_t *vrij, const uint8_t *via_ok, const float *extra,
             const float *vkost, float viakost, const float *stap, const float *draai, const float *h,
             int64_t nbron, const int64_t *bron, const int16_t *doel, const uint8_t *doel_laag,
             int64_t maxstap, int64_t *pad_uit, int64_t maxpad, int32_t *doel_uit) {
    int64_t N = (int64_t)nx * ny;
    int64_t S = N * nl * 9;
    if (S >= 0xFFFFFFFFLL) return -2;
    float *g = malloc(S * sizeof(float));
    uint8_t *ouder = malloc(S);
    if (!g || !ouder) { free(g); free(ouder); return -3; }
    for (int64_t i = 0; i < S; i++) g[i] = INFINITY;
    Heap hp = {0};
    for (int64_t i = 0; i < nbron; i++) {
        int64_t li = bron[i] / N, c = bron[i] % N;
        uint32_t s = (uint32_t)((li * N + c) * 9 + 8);
        if (g[s] == 0) continue;
        g[s] = 0; ouder[s] = 255;
        push(&hp, h[c], s);
    }
    int64_t teller = 0;
    int64_t gevonden = -1;
    while (hp.n) {
        Item it = pop(&hp);
        uint32_t s = it.s;
        int d = s % 9;
        int64_t node = s / 9, li = node / N, c = node % N;
        float gg = g[s];
        if (it.f > gg + h[c] + 1e-3f) continue;
        if (doel[c] && (doel_laag[c] >> li & 1) && gg > 0) { gevonden = s; break; }
        if (++teller > maxstap) { gevonden = -5; break; }
        int x = (int)(c % nx), y = (int)(c / nx);
        for (int nd = 0; nd < 8; nd++) {
            int xx = x + DX[nd], yy = y + DY[nd];
            if (xx < 0 || yy < 0 || xx >= nx || yy >= ny) continue;
            int64_t j = (int64_t)yy * nx + xx;
            int64_t lj = li * N + j;
            if (!vrij[lj] && !(doel[j] && (doel_laag[j] >> li & 1))) continue;
            /* schuin langs een hoek: beide rechte buren moeten ook vrij zijn (geen sluiproute door een kier) */
            if (nd & 1) {
                if (!vrij[li * N + (int64_t)y * nx + xx] || !vrij[li * N + (int64_t)yy * nx + x]) continue;
            }
            float t = 0;
            if (d < 8) {
                int k = abs(nd - d); if (k > 4) k = 8 - k;
                t = draai[k];
                if (isinf(t)) continue;
            }
            float ng = gg + stap[li * 8 + nd] + t + (extra ? extra[lj] : 0.0f);
            uint32_t m = (uint32_t)(lj * 9 + nd);
            if (ng < g[m]) {
                g[m] = ng; ouder[m] = (uint8_t)d;          /* zelfde laag: bits 0-3 = vorige richting */
                push(&hp, ng + h[j], m);
            }
        }
        if (via_ok[c]) {
            float vk = vkost ? vkost[c] : viakost;
            for (int lj = 0; lj < nl; lj++) {
                if (lj == li || !vrij[(int64_t)lj * N + c]) continue;
                float ng = gg + vk + (extra ? extra[(int64_t)lj * N + c] : 0.0f);
                uint32_t m = (uint32_t)(((int64_t)lj * N + c) * 9 + 8);
                if (ng < g[m]) {
                    g[m] = ng; ouder[m] = (uint8_t)(0x40 | (li << 4) | d);
                    push(&hp, ng + h[c], m);
                }
            }
        }
    }
    free(hp.a);
    int64_t n = -1;
    if (gevonden == -5) n = -5;
    else if (gevonden >= 0) {
        /* terugvolgen */
        n = 0;
        uint32_t s = (uint32_t)gevonden;
        int64_t c0 = (s / 9) % N;
        *doel_uit = doel[c0];
        for (;;) {
            int64_t node = s / 9, li = node / N, c = node % N;
            if (n < maxpad) pad_uit[n] = node;
            n++;
            uint8_t o = ouder[s];
            if (o == 255) break;
            if (o & 0x40) {
                int64_t lp = (o >> 4) & 3;
                s = (uint32_t)((lp * N + c) * 9 + (o & 15));
            } else {
                int d = s % 9;
                int x = (int)(c % nx) - DX[d], y = (int)(c / nx) - DY[d];
                s = (uint32_t)((li * N + (int64_t)y * nx + x) * 9 + o);
            }
        }
    }
    free(g); free(ouder);
    return n;
}
