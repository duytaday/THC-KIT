declare module '@d3fc/d3fc-shape' {
 type Point={date:number;open:number;high:number;low:number;close:number};
 interface Shape { (data:Point[]):string; width(w:number):Shape }
 export function shapeCandlestick():Shape;
}
