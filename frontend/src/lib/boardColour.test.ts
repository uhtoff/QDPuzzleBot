import { describe, expect, it } from "vitest";
import { plainColour } from "./boardColour";

const px = (...rgba: number[][]) => Uint8ClampedArray.from(rgba.flat());

describe("plainColour", () => {
  it("names the colour of pixels that are all the same, channel by channel", () => {
    expect(plainColour(px([58, 9, 200, 255], [58, 9, 200, 255], [58, 9, 200, 255]))).toBe("#3a09c8");
  });
  it("allows a hair of difference and no more", () => {
    expect(plainColour(px([58, 58, 58, 255], [60, 56, 58, 255]))).toBe("#3a3a3a");
    expect(plainColour(px([58, 58, 58, 255], [58, 58, 61, 255]))).toBeNull();
  });
  it("is null for a picture with any other colour in it, wherever it is", () => {
    expect(plainColour(px([255, 255, 255, 255], [255, 255, 255, 255], [255, 0, 0, 255]))).toBeNull();
    expect(plainColour(px([255, 0, 0, 255], [255, 255, 255, 255], [255, 255, 255, 255]))).toBeNull();
  });
  it("is null when any pixel is see-through, and for no pixels", () => {
    expect(plainColour(px([9, 9, 9, 255], [9, 9, 9, 254]))).toBeNull();
    expect(plainColour(px())).toBeNull();
  });
});
