// Adapter only. The two datasets differ in whether pair order matters.
mod levenshtein;
use std::{slice, str};

#[repr(C)]
pub struct Word {
    data: *const u8,
    length: usize,
}
extern "C" {
    fn malloc(bytes: usize) -> *mut u64;
}

// The local benchmark supplies the validated corpus and frees the returned allocation.
#[no_mangle]
pub unsafe extern "C" fn distances(data: *const Word, count: usize, ordered: usize) -> *mut u64 {
    let words: Vec<&str> = slice::from_raw_parts(data, count).iter().map(|w| {
        str::from_utf8(slice::from_raw_parts(w.data, w.length)).unwrap()
    }).collect();
    let pairs = count * (count - 1) / if ordered != 0 { 1 } else { 2 };
    let out = malloc(pairs * std::mem::size_of::<u64>());
    if out.is_null() { return out; }
    let mut k = 0;
    for (i, a) in words.iter().enumerate() {
        for (j, b) in words.iter().enumerate().skip(if ordered != 0 { 0 } else { i+1 }) {
            if i == j { continue; }
            out.add(k).write(levenshtein::levenshtein_distance::<u32>(a,b) as u64);
            k += 1;
        }
    }
    assert_eq!(k, pairs);
    out
}
