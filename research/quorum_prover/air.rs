//! Native Rule 2 quorum arithmetic for a six-seat, all-active, no-first-day window.
//! The caller authenticates the 17 u32 words, including participation and the
//! timely/late masks. This AIR checks weights and ordering, never signatures.
use p3_air::{Air, AirBuilder, BaseAir, WindowAccess};
use p3_field::{Field, PrimeCharacteristicRing};
use p3_goldilocks::Goldilocks as F;
use p3_matrix::dense::RowMajorMatrix;

pub struct ApplicationAir {}
const WIDTH: usize = 21;
const WORDS: usize = 17;

impl<T> BaseAir<T> for ApplicationAir {
    fn width(&self) -> usize {
        WIDTH
    }
    fn num_public_values(&self) -> usize {
        WORDS
    }
    fn max_constraint_degree(&self) -> Option<usize> {
        Some(2)
    }
}

impl<AB: AirBuilder> Air<AB> for ApplicationAir {
    fn eval(&self, b: &mut AB) {
        let main = b.main();
        let x = main.current_slice();
        let y = main.next_slice();
        let p = |i: usize| -> AB::Expr { b.public_values()[i].into() };
        let p: [AB::Expr; WORDS] = std::array::from_fn(p);
        // A six-row pulse selects exactly one public weight at each seat.
        let mut weight = AB::Expr::ZERO;
        let mut total = AB::Expr::ZERO;
        for i in 0..6 {
            if i == 0 {
                b.when_first_row().assert_one(x[i]);
                b.when_transition().assert_zero(y[i]);
            } else {
                b.when_first_row().assert_zero(x[i]);
                b.when_transition().assert_eq(y[i], x[i - 1]);
            }
            weight += x[i] * p[i].clone();
            total += p[i].clone();
        }
        b.assert_eq(total, p[6].clone());
        b.assert_eq(p[6].clone(), p[7].clone());
        b.assert_zero(p[8].clone());

        // Consume exactly six low bits from each mask and the corresponding
        // remaining credit. The last lane is the H carry, never a quorum input.
        let bit = |i: usize| x[6 + i] - (y[6 + i] + y[6 + i]);
        for i in 0..4 {
            b.when_first_row().assert_eq(x[6 + i], p[9 + i].clone());
            let mut credit = p[13 + i].clone();
            if i == 3 {
                credit -= p[15].clone();
            }
            b.when_first_row().assert_eq(x[10 + i], credit);
            b.when_transition().assert_bool(bit(i));
            b.when_transition()
                .assert_eq(x[10 + i] - y[10 + i], bit(i) * weight.clone());
            b.when(x[5]).assert_zero(y[6 + i]);
            b.when(x[5]).assert_zero(y[10 + i]);
        }
        b.when_transition().assert_zero(bit(2) * bit(3));

        // W=X and F=0: 6*t > 2*max(2*X,W-F) iff 3*t - 2*W - 1 >= 0.
        // Each valid surplus fits 32 bits since t <= W <= u32::MAX.
        // At row 32 the product relation forces the remainder to vanish.
        // The previous 32 binary digits therefore represent an ordinary
        // unsigned integer. Negative residues cannot pass as small integers.
        b.when_first_row().assert_zero(x[14]);
        b.when_transition().assert_eq(y[14], x[14] + AB::F::ONE);
        for i in 0..3 {
            let slack = p[13 + i].clone() * AB::F::from_u32(3) - p[6].clone().double() - AB::F::ONE;
            b.when_first_row().assert_eq(x[15 + i], slack);
            b.when_transition()
                .assert_bool(x[15 + i] - (y[15 + i] + y[15 + i]));
            b.assert_eq(x[15 + i], (x[14] - AB::F::from_u32(32)) * x[18 + i]);
        }
    }
}

pub fn trace(n: usize) -> (RowMajorMatrix<F>, Vec<F>) {
    assert!(n > 32);
    let raw = std::fs::read("native.bin").expect("run fixture.py before proving");
    assert_eq!(raw.len(), 4 * WORDS);
    let p: Vec<u64> = raw
        .chunks_exact(4)
        .map(|s| u32::from_be_bytes(s.try_into().unwrap()) as u64)
        .collect();
    let public: Vec<F> = p.iter().copied().map(F::from_u64).collect();
    let mut credit = [public[13], public[14], public[15], public[16] - public[15]];
    let mut trace = Vec::with_capacity(n * WIDTH);
    for r in 0..n {
        let mut row = [F::ZERO; WIDTH];
        if r < 6 {
            row[r] = F::ONE;
        }
        for i in 0..4 {
            let mask = p[9 + i] >> r.min(32);
            row[6 + i] = F::from_u64(mask);
            row[10 + i] = credit[i];
            if r < 6 && mask & 1 != 0 {
                credit[i] -= public[r];
            }
        }
        row[14] = F::from_usize(r);
        if r < 32 {
            let inv = (row[14] - F::from_u32(32)).inverse();
            for i in 0..3 {
                let surplus = (3 * p[13 + i]).wrapping_sub(2 * p[6] + 1) as u32;
                row[15 + i] = F::from_u32(surplus >> r);
                row[18 + i] = row[15 + i] * inv;
            }
        }
        trace.extend(row);
    }
    (RowMajorMatrix::new(trace, WIDTH), public)
}
