// Same integer corrections as controls.c, with Swift's checked indexing.
private let powers: [UInt64] = [
    1, 10, 100, 1000, 10000, 100000, 1000000, 10000000, 100000000, 1000000000,
    10000000000, 100000000000, 1000000000000, 10000000000000, 100000000000000,
    1000000000000000, 10000000000000000, 100000000000000000,
    1000000000000000000, 10000000000000000000
]

@_cdecl("swift_log")
public func integerLog(_ x: UInt64) -> UInt64 {
    let k = ((64 - x.leadingZeroBitCount) * 1233) >> 12
    return UInt64(k) &- (x < powers[k] ? 1 : 0)
}

@_cdecl("swift_root")
public func integerRoot(_ x: UInt64) -> UInt64 {
    let y = UInt64(Double(x).squareRoot())
    let square = y.multipliedFullWidth(by: y)
    return y &- (square.high != 0 || square.low > x ? 1 : 0)
}
