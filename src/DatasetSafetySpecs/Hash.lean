/-
# SHA-256 Hash Module

Nat-based SHA-256 *implementation* for dataset lineage proof hashes.

Honesty / scope:
- This is an executable reference implementation plus shared test vectors
  against Python `hashlib.sha256`.
- It is **not** a FIPS 180-4 machine-checked correctness proof of SHA-256.
- Cross-language parity is enforced by the vectors below and by Python tests
  in `extracted/python/tests/test_hash_vectors.py`.
-/

namespace Hash

def u32Mask : Nat := 0xFFFFFFFF

def toU32 (n : Nat) : Nat := n &&& u32Mask

/-- Logical left shift on a 32-bit word. -/
def shiftLeft (x : Nat) (n : Nat) : Nat :=
  toU32 (x * (Nat.pow 2 (n % 32)))

/-- Logical right shift on a 32-bit word. -/
def shiftRight (x : Nat) (n : Nat) : Nat :=
  x / (Nat.pow 2 (n % 32))

/-- Unbounded Nat right shift (for 64-bit length encoding). -/
def natShiftRight (x : Nat) (n : Nat) : Nat :=
  x / (Nat.pow 2 n)

/-- SHA-256 uses rotate-right on 32-bit words. -/
def rotr32 (x : Nat) (n : Nat) : Nat :=
  let k := n % 32
  if k = 0 then toU32 x
  else toU32 (shiftRight x k ||| shiftLeft x (32 - k))

def ch (x y z : Nat) : Nat :=
  toU32 ((x &&& y) ^^^ ((x ^^^ u32Mask) &&& z))

def maj (x y z : Nat) : Nat :=
  toU32 ((x &&& y) ^^^ (x &&& z) ^^^ (y &&& z))

def bsig0 (x : Nat) : Nat :=
  toU32 (rotr32 x 2 ^^^ rotr32 x 13 ^^^ rotr32 x 22)

def bsig1 (x : Nat) : Nat :=
  toU32 (rotr32 x 6 ^^^ rotr32 x 11 ^^^ rotr32 x 25)

def ssig0 (x : Nat) : Nat :=
  toU32 (rotr32 x 7 ^^^ rotr32 x 18 ^^^ shiftRight x 3)

def ssig1 (x : Nat) : Nat :=
  toU32 (rotr32 x 17 ^^^ rotr32 x 19 ^^^ shiftRight x 10)

def kConstants : List Nat := [
  0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
  0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
  0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
  0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
  0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
  0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
  0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
  0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2
]

def initH : List Nat := [
  0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
  0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19
]

def uint32FromBytes (bytes : List UInt8) (start : Nat) : Nat :=
  toU32 (shiftLeft bytes[start]!.toNat 24 |||
    shiftLeft bytes[start + 1]!.toNat 16 |||
    shiftLeft bytes[start + 2]!.toNat 8 |||
    bytes[start + 3]!.toNat)

def natToUInt8 (n : Nat) : UInt8 :=
  UInt8.ofNat (n &&& 0xff)

def padMessage (msg : List UInt8) : List UInt8 :=
  let bitLen := msg.length * 8
  let withOne := msg ++ [0x80]
  let padLen := (56 - (withOne.length % 64)) % 64
  let padding := List.replicate padLen (0 : UInt8)
  let lenBytes : List UInt8 := [
    natToUInt8 (natShiftRight bitLen 56), natToUInt8 (natShiftRight bitLen 48),
    natToUInt8 (natShiftRight bitLen 40), natToUInt8 (natShiftRight bitLen 32),
    natToUInt8 (natShiftRight bitLen 24), natToUInt8 (natShiftRight bitLen 16),
    natToUInt8 (natShiftRight bitLen 8), natToUInt8 bitLen
  ]
  withOne ++ padding ++ lenBytes

partial def expandW (w : List Nat) (i : Nat) : List Nat :=
  if i ≥ 64 then w
  else
    let s0 := ssig0 w[i - 15]!
    let s1 := ssig1 w[i - 2]!
    let wi := toU32 (w[i - 16]! + s0 + w[i - 7]! + s1)
    expandW (w ++ [wi]) (i + 1)

partial def compressRound (i : Nat) (a b c d e f g hh : Nat) (w : List Nat) : List Nat :=
  if i ≥ 64 then [a, b, c, d, e, f, g, hh]
  else
    let t1 := toU32 (hh + bsig1 e + ch e f g + kConstants[i]! + w[i]!)
    let t2 := toU32 (bsig0 a + maj a b c)
    -- a←T1+T2, b←a, c←b, d←c, e←d+T1, f←e, g←f, h←g
    compressRound (i + 1) (toU32 (t1 + t2)) a b c (toU32 (d + t1)) e f g w

def processBlock (h : List Nat) (block : List UInt8) : List Nat :=
  let w0 := List.range 16 |>.map (fun i => uint32FromBytes block (i * 4))
  let w := expandW w0 16
  match h with
  | [a0, b0, c0, d0, e0, f0, g0, h0] =>
    match compressRound 0 a0 b0 c0 d0 e0 f0 g0 h0 w with
    | [a1, b1, c1, d1, e1, f1, g1, h1] =>
      [toU32 (a0 + a1), toU32 (b0 + b1), toU32 (c0 + c1), toU32 (d0 + d1),
       toU32 (e0 + e1), toU32 (f0 + f1), toU32 (g0 + g1), toU32 (h0 + h1)]
    | _ => h
  | _ => h

partial def compressBlocks (padded : List UInt8) (idx numBlocks : Nat) (state : List Nat) : List Nat :=
  if idx ≥ numBlocks then state
  else
    let block := padded.drop (idx * 64) |>.take 64
    compressBlocks padded (idx + 1) numBlocks (processBlock state block)

def compressMessage (msg : List UInt8) : List Nat :=
  let padded := padMessage msg
  compressBlocks padded 0 (padded.length / 64) initH

def hexDigit (n : Nat) : Char :=
  if n < 10 then Char.ofNat (n + 48) else Char.ofNat (n + 87)

/-- Format a 32-bit word as 8 lowercase hex digits (MSB nibble first). -/
def uint32ToHex (x : Nat) : String :=
  let rec go (i : Nat) (acc : List Char) : List Char :=
    match i with
    | 0 => acc
    | n + 1 =>
      -- i counts down from 8..1; nibble index is n (7..0), MSB first via append
      let nibble := (shiftRight x (n * 4)) &&& 0xf
      go n (acc ++ [hexDigit nibble])
  String.mk (go 8 [])

def sha256_bytes (msg : List UInt8) : String :=
  let digest := compressMessage msg
  String.join (digest.map uint32ToHex)

def stringToUtf8 (s : String) : List UInt8 :=
  s.toUTF8.toList

def sha256_string (s : String) : String :=
  sha256_bytes (stringToUtf8 s)

def hash_strings (data : List String) : String :=
  sha256_string (String.join (data.intersperse "\n"))

def empty_hash : String :=
  "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"

/-- Shared Lean/Python conformance vectors (implementation checks, not FIPS proofs). -/
structure HashVector where
  label : String
  input : List String
  expected : String

def shared_hash_vectors : List HashVector := [
  { label := "empty_list", input := [], expected := empty_hash },
  { label := "empty_string", input := [""], expected := empty_hash },
  { label := "single_a",
    input := ["a"],
    expected := "ca978112ca1bbdcafac231b39a23dc4da786eff8147c4e72b9807785afee48bb" },
  { label := "abc",
    input := ["abc"],
    expected := "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad" },
  { label := "two_lines_a_b",
    input := ["a", "b"],
    expected := "7e18f737311b2dc3b2f269dd78396b0351f14fb66efa879f768cb23181883c78" },
  { label := "proof_components",
    input := ["inh", "filter", "outh"],
    expected := "d5031d67e5443bb85d7c10110fd1d6b489e4d2855e2ce944f1380130aee892c5" }
]

/-- Return true iff every shared vector matches `hash_strings`. -/
def verify_shared_hash_vectors : Bool :=
  shared_hash_vectors.all fun v => hash_strings v.input == v.expected

end Hash
