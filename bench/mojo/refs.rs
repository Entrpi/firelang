#![no_std]
#[panic_handler]
fn p(_: &core::panic::PanicInfo) -> ! { loop {} }
#[no_mangle]
pub extern "C" fn rlog(x: u64) -> u64 { u64::from(unsafe { x.checked_ilog10().unwrap_unchecked() }) }
#[no_mangle]
pub extern "C" fn rsqt(x: u64) -> u64 { x.isqrt() }
