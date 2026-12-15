import Std

namespace Fire.Frame

-- Decode the five fields of the unsigned-offset subset of 64-bit LDP/STP.
-- The backend stores offsets in bytes, but imm7 counts eight-byte words.
theorem pairFields (slot i opcode : Nat) (kind : opcode = 0xa9000000 ∨ opcode = 0xa9400000)
    (aligned : slot % 8 = 0) (fits : slot ≤ 504) (args : i < 7) :
    let ins := opcode + slot * 4096 + (i + 1) * 1024 + 992 + i
    ins / 4194304 = opcode / 4194304 ∧
    ins / 32768 % 128 = slot / 8 ∧ slot / 8 < 64 ∧
    ins / 1024 % 32 = i + 1 ∧ ins / 32 % 32 = 31 ∧ ins % 32 = i := by
  have base : opcode % 4194304 = 0 := by rcases kind with rfl | rfl <;> decide
  let ins := opcode + slot * 4096 + (i + 1) * 1024 + 992 + i
  have fields : ins % 4194304 = slot * 4096 + (i + 1) * 1024 + 992 + i := by
    unfold ins
    have b : slot * 4096 + (i + 1) * 1024 + 992 + i < 4194304 := by omega
    conv => lhs; rw [Nat.add_assoc, Nat.add_assoc, Nat.add_assoc, Nat.add_mod, base, Nat.zero_add, Nat.mod_mod]
    rw [← Nat.add_assoc, ← Nat.add_assoc, Nat.mod_eq_of_lt b]
  change ins / _ = _ ∧ ins / _ % _ = _ ∧ _ ∧ ins / _ % _ = _ ∧ ins / _ % _ = _ ∧ ins % _ = _
  rw [← Nat.mod_mul_right_div_self, ← Nat.mod_mul_right_div_self ins 1024,
      ← Nat.mod_mul_right_div_self ins 32]
  have lo : ins % 32768 = (i + 1) * 1024 + 992 + i := by
    have z : slot * 4096 % 32768 = 0 := by
      rw [show 32768 = 8 * 4096 from rfl, Nat.mul_mod_mul_right, aligned]
    rw [← Nat.mod_mod_of_dvd ins (by decide : 32768 ∣ 4194304), fields,
        Nat.add_assoc, Nat.add_assoc, Nat.add_mod, z, Nat.zero_add, Nat.mod_mod, ← Nat.add_assoc]
    apply Nat.mod_eq_of_lt; omega
  have low : ins % 1024 = 992 + i := by
    rw [← Nat.mod_mod_of_dvd ins (by decide : 1024 ∣ 32768), lo, Nat.add_assoc, Nat.mul_add_mod_self_right]
    apply Nat.mod_eq_of_lt; omega
  have last : ins % 32 = i := by
    rw [← Nat.mod_mod_of_dvd ins (by decide : 32 ∣ 1024), low, Nat.add_mod]
    simp [Nat.mod_eq_of_lt (show i < 32 by omega)]
  change ins / _ = _ ∧ ins % 4194304 / _ = _ ∧ _ ∧ ins % 32768 / _ = _ ∧ ins % 1024 / _ = _ ∧ _
  unfold ins at *
  omega

-- Model a private, in-bounds frame as word cells indexed by byte offset.
-- A pair never aliases its two slots, and leaves all other cells alone.
abbrev Frame := Nat → BitVec 64

def store (mem : Frame) (offset : Nat) (v : BitVec 64) : Frame :=
  fun j => if j = offset then v else mem j

theorem pairStore (mem : Frame) (slot : Nat) (a b : BitVec 64) :
    store (store mem slot a) (slot + 8) b =
      fun j => if j = slot then a else if j = slot + 8 then b else mem j := by
  funext j
  simp only [store]
  split <;> split <;> first | rfl | omega

theorem pairRead (mem : Frame) (slot : Nat) (a b : BitVec 64) :
    let after := store (store mem slot a) (slot + 8) b
    (after slot, after (slot + 8)) = (a, b) := by
  simp [store]

end Fire.Frame
