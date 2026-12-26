import CoreGraphics
import Foundation
import ImageIO
import UniformTypeIdentifiers
let folder = URL(fileURLWithPath:CommandLine.arguments[1])
for size in [16,32,128,256,512] {
    for scale in [1,2] {
        let n=size*scale
        let color=CGColorSpaceCreateDeviceRGB()
        let c=CGContext(data:nil,width:n,height:n,bitsPerComponent:8,bytesPerRow:0,space:color,bitmapInfo:CGImageAlphaInfo.premultipliedLast.rawValue)!
        c.scaleBy(x:CGFloat(n)/1024,y:CGFloat(n)/1024)
        func rgb(_ r:CGFloat,_ g:CGFloat,_ b:CGFloat) -> CGColor { CGColor(red:r,green:g,blue:b,alpha:1) }
        c.addPath(CGPath(roundedRect:CGRect(x:88,y:88,width:848,height:848),cornerWidth:194,cornerHeight:194,transform:nil))
        c.clip()
        let gradient=CGGradient(colorsSpace:color,colors:[rgb(0.04,0.08,0.19),rgb(0.08,0.20,0.28),rgb(0.25,0.21,0.55)] as CFArray,locations:nil)!
        c.drawLinearGradient(gradient,start:CGPoint(x:126,y:120),end:CGPoint(x:889,y:922),options:[.drawsBeforeStartLocation,.drawsAfterEndLocation])
        c.translateBy(x:512,y:512)
        let mint=rgb(0.51,0.99,0.85)
        c.setStrokeColor(mint);c.setLineWidth(46)
        c.strokeEllipse(in:CGRect(x:-284,y:-284,width:568,height:568))
        c.setFillColor(rgb(0.91,1,0.98))
        c.beginPath();c.move(to:CGPoint(x:0,y:189))
        for _ in 0..<4 {
            c.addCurve(to:CGPoint(x:189,y:0),control1:CGPoint(x:26,y:47),control2:CGPoint(x:47,y:26))
            c.rotate(by:-CGFloat.pi/2)
        }
        c.closePath();c.fillPath()
        c.fillEllipse(in:CGRect(x:139,y:139,width:124,height:124))
        let file=folder.appendingPathComponent("icon_\(size)x\(size)"+(scale==2 ? "@2x" : "")+".png")
        let writer=CGImageDestinationCreateWithURL(file as CFURL,UTType.png.identifier as CFString,1,nil)!
        CGImageDestinationAddImage(writer,c.makeImage()!,nil)
        precondition(CGImageDestinationFinalize(writer))
    }
}
func chunk(_ type:String,_ data:Data)->Data {
    var result=Data(type.utf8)
    var length=UInt32(data.count+8).bigEndian
    withUnsafeBytes(of:&length) {result.append(contentsOf:$0)}
    result.append(data)
    return result
}
var icons=Data()
for (k,v) in [("icp4","16x16"),("icp5","32x32"),("ic07","128x128"),("ic08","256x256"),("ic09","512x512"),("ic10","512x512@2x"),("ic11","16x16@2x"),("ic12","32x32@2x"),("ic13","128x128@2x"),("ic14","256x256@2x")] {
    icons.append(chunk(k,try Data(contentsOf:folder.appendingPathComponent("icon_\(v).png"))))
}
try chunk("icns",icons).write(to:URL(fileURLWithPath:CommandLine.arguments[2]))
