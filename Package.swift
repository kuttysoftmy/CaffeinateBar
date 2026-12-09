// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "CaffeinateBar",
    platforms: [
        .macOS(.v13),
    ],
    products: [
        .library(
            name: "CaffeinateBarCore",
            targets: ["CaffeinateBarCore"]
        ),
        .executable(
            name: "CaffeinateBar",
            targets: ["CaffeinateBar"]
        ),
    ],
    targets: [
        .target(
            name: "CaffeinateBarCore"
        ),
        .executableTarget(
            name: "CaffeinateBar",
            dependencies: ["CaffeinateBarCore"]
        ),
        .testTarget(
            name: "CaffeinateBarCoreTests",
            dependencies: ["CaffeinateBarCore"]
        ),
    ]
)
