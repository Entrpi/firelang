use std::{env, hint::black_box, io, time::Instant};

type Kernel = unsafe extern "C" fn(u64) -> u64;

unsafe extern "C" {
    fn flog(x: u64) -> u64;
    fn rlog(x: u64) -> u64;
    fn zlog(x: u64) -> u64;
    fn slog(x: u64) -> u64;
    fn fsqt(x: u64) -> u64;
    fn rsqt(x: u64) -> u64;
    fn zsqt(x: u64) -> u64;
    fn ssqt(x: u64) -> u64;
}

#[cfg(not(mixed))]
const TASKS: [[Kernel; 4]; 2] = [[flog, rlog, zlog, slog], [fsqt, rsqt, zsqt, ssqt]];

#[cfg(mixed)]
unsafe extern "C" {
    fn mlog(x: u64) -> u64;
    fn blog(x: u64) -> u64;
    fn msqt(x: u64) -> u64;
    fn bsqt(x: u64) -> u64;
    fn c_log(x: u64) -> u64;
    fn cpp_log(x: u64) -> u64;
    fn swift_log(x: u64) -> u64;
    fn c_root(x: u64) -> u64;
    fn cpp_root(x: u64) -> u64;
    fn swift_root(x: u64) -> u64;
}

#[cfg(mixed)]
const TASKS: [[Kernel; 9]; 2] = [
    [flog, rlog, zlog, slog, mlog, blog, c_log, cpp_log, swift_log],
    [fsqt, rsqt, zsqt, ssqt, msqt, bsqt, c_root, cpp_root, swift_root],
];

fn validate() -> Vec<u64> {
    let mut values = Vec::new();
    for line in io::stdin().lines() {
        let row = line.unwrap();
        let fields: Vec<u64> = row.split_whitespace().map(|s| s.parse().unwrap()).collect();
        let x = fields[0];
        values.push(x);
        for (task, variants) in TASKS.iter().enumerate() {
            if x == 0 && task == 0 {
                continue;
            }
            for (id, kernel) in variants.iter().enumerate() {
                // All exports take and return a u64. Log requires x > 0.
                let got = unsafe { kernel(x) };
                assert_eq!(got, fields[task + 1], "task {task} variant {id} input {x}");
            }
        }
    }
    values
}

#[inline(never)]
fn run(kernel: Kernel, repeats: usize, _values: &[u64]) -> (u128, u64) {
    let call = black_box(kernel);
    let mut sum = 0;
    let start = Instant::now();
    for _ in 0..repeats {
        #[cfg(mixed)]
        for &x in black_box(_values) {
            sum += black_box(unsafe { call(black_box(x)) });
        }
        #[cfg(not(mixed))]
        for shift in (0..64).step_by(8) {
            for i in 1u64..=100 {
                let x = black_box(i << shift);
                // x is nonzero since shift <= 56 and 1 <= i <= 100.
                sum += black_box(unsafe { call(x) });
            }
        }
    }
    (start.elapsed().as_nanos(), sum)
}

fn main() {
    let args: Vec<usize> = env::args().skip(1).map(|s| s.parse().unwrap()).collect();
    let (warmups, rounds, repeats) = (args[0], args[1], args[2]);
    let values = validate();
    for r in 0..warmups + rounds {
        for (task, variants) in TASKS.iter().enumerate() {
            for position in 0..variants.len() {
                let id = (position + r) % variants.len();
                let (ns, sum) = run(variants[id], repeats, &values);
                println!("{r} {task} {id} {ns} {sum}");
            }
        }
    }
}
