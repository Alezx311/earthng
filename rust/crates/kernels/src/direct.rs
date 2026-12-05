//! fast_profile.solve's exact solve: the profile system (the CSR matrix plus the active clearance
//! springs) factorised by sparse Cholesky (faer) instead of conjugate gradients from zero to a
//! relative residual of 1e-3. CG stopped far from the minimum: the heights depended on where it
//! started (a warm start moved them by up to 9.4 m). The factor gives the minimum itself.
//!
//! The pattern holds every crossing's 4 x 4 block whether its spring is active or not, so one
//! symbolic analysis (fill-reducing ordering included) serves all the passes of a solve; each pass
//! factorises the new values only.

use faer::linalg::solvers::SolveCore;
use faer::sparse::linalg::solvers::{Llt, SymbolicLlt};
use faer::sparse::{SparseColMatRef, SymbolicSparseColMatRef};
use faer::{Conj, MatMut, Side};
use rayon::prelude::*;

use crate::{Csr, Springs};

const NONE: usize = usize::MAX;

pub struct Direct {
    n: usize,
    // the CSR pattern and the crossings the analysis was made for
    ptr: Vec<i64>,
    col: Vec<i64>,
    xv: [Vec<i64>; 4],
    // the lower triangle (row >= column) by columns, rows sorted
    col_ptr: Vec<usize>,
    row_idx: Vec<usize>,
    // where each CSR entry goes in the values (NONE: the upper triangle) and each crossing's 16
    // ordered pairs (i, j) (NONE where v_i < v_j: the mirror of a lower entry)
    m_pos: Vec<usize>,
    s_pos: Vec<usize>,
    symbolic: SymbolicLlt<usize>,
    // the last factor and the values it was made of: a pass whose matrix is the same (only the
    // springs' aims moved) solves with it again
    last: std::cell::RefCell<Option<(Vec<f64>, Llt<usize, f64>)>>,
}

impl Direct {
    pub fn new(a: &Csr, springs: &Springs) -> Result<Direct, String> {
        let n = a.rows();
        let ncross = springs.active.len();
        let xv: [Vec<i64>; 4] = std::array::from_fn(|i| springs.xv[i].to_vec());
        // (column, row) of every lower entry as one key, the duplicates merged
        let mut keys: Vec<u64> = Vec::with_capacity(a.col.len() / 2 + n + 10 * ncross);
        for r in 0..n {
            for e in a.ptr[r] as usize..a.ptr[r + 1] as usize {
                let c = a.col[e] as usize;
                if c >= r {
                    keys.push((r as u64) * (n as u64) + c as u64);
                }
            }
        }
        for k in 0..ncross {
            for i in 0..4 {
                for j in 0..4 {
                    let (vi, vj) = (xv[i][k] as u64, xv[j][k] as u64);
                    if vi >= vj {
                        keys.push(vj * (n as u64) + vi);
                    }
                }
            }
        }
        keys.par_sort_unstable();
        keys.dedup();
        let mut col_ptr = vec![0usize; n + 1];
        let mut row_idx = Vec::with_capacity(keys.len());
        for &key in &keys {
            col_ptr[(key / n as u64) as usize + 1] += 1;
            row_idx.push((key % n as u64) as usize);
        }
        for j in 0..n {
            col_ptr[j + 1] += col_ptr[j];
        }
        drop(keys);
        let at = |c: usize, r: usize| -> usize {
            let rows = &row_idx[col_ptr[c]..col_ptr[c + 1]];
            col_ptr[c] + rows.binary_search(&r).expect("an entry of the pattern")
        };
        let m_pos: Vec<usize> = (0..n)
            .into_par_iter()
            .flat_map_iter(|r| {
                let at = &at;
                (a.ptr[r] as usize..a.ptr[r + 1] as usize).map(move |e| {
                    let c = a.col[e] as usize;
                    if c >= r { at(r, c) } else { NONE }
                })
            })
            .collect();
        let s_pos: Vec<usize> = (0..ncross)
            .into_par_iter()
            .flat_map_iter(|k| {
                let (at, xv) = (&at, &xv);
                (0..16).map(move |p| {
                    let (vi, vj) = (xv[p / 4][k] as usize, xv[p % 4][k] as usize);
                    if vi >= vj { at(vj, vi) } else { NONE }
                })
            })
            .collect();
        let symbolic = {
            let pattern = SymbolicSparseColMatRef::new_checked(n, n, &col_ptr, None, &row_idx);
            SymbolicLlt::try_new(pattern, Side::Lower).map_err(|e| format!("analysis: {e:?}"))?
        };
        Ok(Direct { n, ptr: a.ptr.to_vec(), col: a.col.to_vec(), xv, col_ptr, row_idx, m_pos, s_pos, symbolic,
                    last: std::cell::RefCell::new(None) })
    }

    fn symbolic_len(&self) -> usize {
        self.row_idx.len()
    }

    /// The analysis serves this system: the same CSR pattern and the same crossings.
    pub fn fits(&self, a: &Csr, springs: &Springs) -> bool {
        a.rows() == self.n
            && a.ptr == &self.ptr[..]
            && a.col == &self.col[..]
            && (0..4).all(|i| springs.xv[i] == &self.xv[i][..])
    }

    fn values(&self, a: &Csr, springs: &Springs) -> Vec<f64> {
        let mut v = vec![0.0; self.row_idx.len()];
        for (e, &p) in self.m_pos.iter().enumerate() {
            if p != NONE {
                v[p] += a.data[e];
            }
        }
        for k in 0..springs.active.len() {
            let w = springs.weight * springs.active[k];
            if w == 0.0 {
                continue;
            }
            for p in 0..16 {
                let at = self.s_pos[16 * k + p];
                if at != NONE {
                    v[at] += w * springs.xc[p / 4][k] * springs.xc[p % 4][k];
                }
            }
        }
        v
    }

    /// (x, relative residual |b - A x| / |b|) of the system as it stands, refined once.
    pub fn solve(&self, a: &Csr, springs: &Springs, b: &[f64]) -> Result<(Vec<f64>, f64), String> {
        let n = self.n;
        let clock = std::time::Instant::now();
        let values = self.values(a, springs);
        let mut last = self.last.borrow_mut();
        let reused = last.as_ref().is_some_and(|(v, _)| *v == values);
        if !reused {
            *last = None;
            let pattern = SymbolicSparseColMatRef::new_checked(n, n, &self.col_ptr, None, &self.row_idx);
            let llt = Llt::try_new_with_symbolic(self.symbolic.clone(), SparseColMatRef::new(pattern, &values), Side::Lower)
                .map_err(|e| format!("factor: {e:?}"))?;
            *last = Some((values, llt));
        }
        let llt = &last.as_ref().expect("a factor").1;
        let factored = clock.elapsed().as_secs_f64();
        let mut x = b.to_vec();
        llt.solve_in_place_with_conj(Conj::No, MatMut::from_column_major_slice_mut(&mut x, n, 1));
        let residual = |x: &[f64]| -> Vec<f64> {
            let mut ax = vec![0.0; n];
            crate::matvec(a, springs, x, &mut ax, true);
            b.par_iter().zip(ax.par_iter()).map(|(b, ax)| b - ax).collect()
        };
        // one step of iterative refinement: the weights span seven orders (1e-3 to 1e4)
        let mut r = residual(&x);
        llt.solve_in_place_with_conj(Conj::No, MatMut::from_column_major_slice_mut(&mut r, n, 1));
        x.par_iter_mut().zip(r.par_iter()).for_each(|(x, r)| *x += r);
        let r = residual(&x);
        let norm0 = { let v = crate::dot(b, b).sqrt(); if v == 0.0 { 1.0 } else { v } };
        let rel = crate::dot(&r, &r).sqrt() / norm0;
        if std::env::var_os("EARTHNG_DIRECT_PROFILE").is_some() {
            eprintln!("direct: n {n}, factor {:.3} s{}, solve {:.3} s, L {} entries", factored,
                      if reused { " (reused)" } else { "" }, clock.elapsed().as_secs_f64() - factored, self.symbolic_len());
        }
        if !rel.is_finite() || x.iter().any(|v| !v.is_finite()) {
            return Err(format!("not finite (residual {rel})"));
        }
        Ok((x, rel))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn direct_matches_cg_on_a_small_system() {
        // a chain of 6 with a curvature-like coupling and one spring over 4 variables
        let n = 6usize;
        let mut dense = vec![vec![0.0; n]; n];
        for i in 0..n {
            dense[i][i] += 2.0 + i as f64 * 0.1;
        }
        for i in 0..n - 1 {
            dense[i][i] += 1.0;
            dense[i + 1][i + 1] += 1.0;
            dense[i][i + 1] -= 1.0;
            dense[i + 1][i] -= 1.0;
        }
        let (mut ptr, mut col, mut data) = (vec![0i64], vec![], vec![]);
        for r in 0..n {
            for c in 0..n {
                if dense[r][c] != 0.0 {
                    col.push(c as i64);
                    data.push(dense[r][c]);
                }
            }
            ptr.push(col.len() as i64);
        }
        let diag0: Vec<f64> = (0..n).map(|i| dense[i][i]).collect();
        let (v0, v1, v2, v3) = ([0i64], [1i64], [4i64], [5i64]);
        let (c0, c1, c2, c3) = ([0.4], [0.6], [-0.3], [-0.7]);
        let active = [1.0];
        let springs = Springs { xv: [&v0, &v1, &v2, &v3], xc: [&c0, &c1, &c2, &c3], active: &active, weight: 50.0 };
        let a = Csr { ptr: &ptr, col: &col, data: &data };
        let b = [1.0, -2.0, 0.5, 3.0, 0.0, 1.5];
        let direct = Direct::new(&a, &springs).unwrap();
        assert!(direct.fits(&a, &springs));
        let (x, rel) = direct.solve(&a, &springs, &b).unwrap();
        assert!(rel < 1e-12, "residual {rel}");
        let (y, _, _) = crate::cg(&a, &diag0, &springs, &b, 200, 1e-14);
        for i in 0..n {
            assert!((x[i] - y[i]).abs() < 1e-9, "{i}: {} vs {}", x[i], y[i]);
        }
        // the same analysis with the spring off
        let off = [0.0];
        let quiet = Springs { active: &off, ..springs };
        let (x, _) = direct.solve(&a, &quiet, &b).unwrap();
        let (y, _, _) = crate::cg(&a, &diag0, &quiet, &b, 200, 1e-14);
        for i in 0..n {
            assert!((x[i] - y[i]).abs() < 1e-9);
        }
    }
}
