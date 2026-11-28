import type { Point } from "../canvasMath";

export type { Point };

export type Blend = "normal" | "multiply" | "screen" | "difference";
export type Crop = { x: number; y: number; w: number; h: number }; // source pixels
export type Bounds = { x: number; y: number; w: number; h: number };
export type Layer = {
  id: string;
  label: string;
  srcW: number;
  srcH: number; // natural size of the source image
  cx: number;
  cy: number; // centre of the cropped area, background px
  sx: number;
  sy: number; // scale; 1 = one source px per background px
  rot: number; // degrees, clockwise
  opacity: number; // 0..1
  blend: Blend;
  crop: Crop; // full image = {x:0,y:0,w:srcW,h:srcH}
  flipX: boolean;
  visible: boolean;
};
export type Background = {
  id: string;
  label: string;
  srcW: number;
  srcH: number;
  crop: Crop;
  flipX: boolean;
  w: number;
  h: number; // displayed size in background px (= crop size unless reduced)
  opacity: number;
  visible: boolean;
};
export type Scene = { background: Background | null; layers: Layer[] }; // layers bottom → top
export type Handle =
  | "nw"
  | "n"
  | "ne"
  | "e"
  | "se"
  | "s"
  | "sw"
  | "w"
  | "rotate"
  | "body";
