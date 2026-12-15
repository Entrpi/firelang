#![no_std]

#[no_mangle]
pub extern "C" fn rlog(x: u64) -> u64 {
    u64::from(x.ilog10())
}

#[no_mangle]
pub extern "C" fn rsqt(x: u64) -> u64 {
    x.isqrt()
}
