import Std

namespace Fire

-- UBFX Xd, Xn, #k, #n is UBFM with immr = k and imms = k + n - 1.
theorem divModPow2_extract (x : BitVec 64) (k n : Nat)
    (hn : 0 < n) (hn64 : n < 64) (hfit : k + n ≤ 64) :
    x / 2^k % 2^n = (x.extractLsb (k + n - 1) k).setWidth 64 := by
  have hk : k < 64 := by omega
  have width : k + n - 1 - k + 1 = n := by omega
  apply BitVec.eq_of_toNat_eq
  rw [BitVec.toNat_umod, BitVec.toNat_udiv, BitVec.toNat_pow, BitVec.toNat_pow,
      BitVec.toNat_setWidth_of_le (by omega), BitVec.extractLsb_toNat, width,
      Nat.shiftRight_eq_div_pow]
  change _ / (2^k % 2^64) % (2^n % 2^64) = _
  rw [Nat.mod_eq_of_lt (Nat.pow_lt_pow_right (by decide : 1 < 2) hk),
      Nat.mod_eq_of_lt (Nat.pow_lt_pow_right (by decide : 1 < 2) hn64)]

end Fire
