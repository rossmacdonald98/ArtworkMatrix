# HUB75 to Raspberry Pi Pico/Pico 2 Pin Mapping
*(For V3.8 or earlier versions of the adapter board)*

## Hardware Pinout
| Mark | Pin Description     | Pico Pin | Register Bitmask |
|------|---------------------|----------|------------------|
| R1   | R higher bit data   | GP02     | `1 << 2` (4)     |
| G1   | G higher bit data   | GP03     | `1 << 3` (8)     |
| B1   | B higher bit data   | GP04     | `1 << 4` (16)    |
| R2   | R lower bit data    | GP05     | `1 << 5` (32)    |
| G2   | G lower bit data    | GP08     | `1 << 8` (256)   |
| B2   | B lower bit data    | GP09     | `1 << 9` (512)   |
| A    | A line selection    | GP10     | `1 << 10` (1024) |
| B    | B line selection    | GP16     | `1 << 16` (65536)|
| C    | C line selection    | GP18     | `1 << 18` (262144)|
| D    | D line selection    | GP20     | `1 << 20` (1048576)|
| E    | E line selection    | GP22     | `1 << 22` (4194304)|
| CLK  | Clock input         | GP11     | `1 << 11` (2048) |
| LAT  | Latch pin           | GP12     | `1 << 12` (4096) |
| OE   | Output enable       | GP13     | `1 << 13` (8192) |
| GND  | Ground              | GND      | -                |

## Software Configuration (RP2350 / Pico 2)
On the RP2350, the SIO register offsets for GPIO output have changed compared to the RP2040. Use these addresses for flicker-free direct register access (Viper/Native):

- **SIO_BASE**: `0xd0000000`
- **GPIO_OUT_SET**: `0x18` (Mapped as `ptr32(0xd0000018)`)
- **GPIO_OUT_CLR**: `0x20` (Mapped as `ptr32(0xd0000020)`)

*Note: The older RP2040 offsets were 0x14 and 0x18 respectively.*

