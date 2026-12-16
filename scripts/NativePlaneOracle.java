// Independent Java 21 oracle for three frozen synthetic fixtures, NOT a general parser.
import java.math.BigDecimal;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.util.*;

class NativePlaneOracle {
    static String sha(byte[] bytes) throws Exception {
        return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes));
    }
    static void check(boolean b, String why) {
        if (!b) throw new AssertionError(why);
    }
    // Only the fixture's ASCII token strings and numbers. No arbitrary JSON input.
    static String json(Object v) {
        if (v instanceof Map<?,?> m) {
            var keys = m.keySet().stream().map(Object::toString).sorted().toList();
            var j = new StringJoiner(",", "{", "}");
            for (String k:keys) j.add(json(k)+":"+json(m.get(k)));
            return j.toString();
        }
        if (v instanceof List<?> a) {
            var j = new StringJoiner(",", "[", "]");
            for (var x:a) j.add(json(x));
            return j.toString();
        }
        if (v instanceof String s) {
            check(s.matches("[A-Za-z0-9._:|<>-]+"),"fixture token");
            return "\""+s+"\"";
        }
        if (v instanceof Integer n) return n.toString();
        throw new AssertionError("unsupported fixture type");
    }
    static byte[] ascii(String s) { return s.getBytes(StandardCharsets.US_ASCII); }
    public static void main(String[] args) throws Exception {
        check(Runtime.version().feature()==21,"Java 21");
        short[] values={-32768,-1024,-1,0,1024,32767};
        var source=ByteBuffer.allocate(12).order(ByteOrder.LITTLE_ENDIAN);
        for(short v:values) source.putShort(v);
        String header="{'descr': '<i2', 'fortran_order': False, 'shape': (2, 3, 1), }";
        // NPY writer's pinned 64-byte aligned header, independent of NumPy.
        int n=64-((10+header.length()+1)%64);
        byte[] h=ascii(header+" ".repeat(n)+"\n");
        var plane=ByteBuffer.allocate(10+h.length+12).order(ByteOrder.LITTLE_ENDIAN);
        plane.put((byte)0x93).put(ascii("NUMPY")).put((byte)1).put((byte)0)
             .putShort((short)h.length).put(h).put(source.array());
        check(plane.array().length==140,"NPY byte length");
        String ns=sha(plane.array()), ss=sha(source.array());
        check(ns.equals("c94923975104c028627e9129661141a7b7367869190d17d473509edb2bd7b67e"),"native bytes");
        var root=Map.of(
          "encoding","NATIVE_PLANE_1",
          "source",Map.of("origin","LOCAL","projectId","synthetic-project","sourceId","source-a",
                          "sourceVersion",1,"sha256",ss,"sizeBytes",12,"format","SYNTHETIC_I16_LE"),
          "selection",Map.of("axes",Map.of("plane",0,"channel",0),"parentGrid",Map.of("height",2,"width",3),
                             "roi",Map.of("x",0,"y",0,"width",3,"height",2)),
          "samples",Map.of("encoding","NPY_1_0","sha256",ns,"sizeBytes",140,"height",2,"width",3,
                           "channels",1,"dtype","<i2","layout","C","channelSemantics","SCALAR"),
          "decoding",Map.of("decoderId","synthetic-i16-le","decoderVersion","1",
                            "policySha256",sha(ascii("synthetic-i16-le-v1"))),
          "geometry",Map.of("state","VERIFIED","spaceId","synthetic-grid","unit","mm",
                            "origin",List.of("10","20","30"),"columnVector",List.of("0.5","0","0"),
                            "rowVector",List.of("0","2","0")),
          "quantitative",Map.of("state","VERIFIED","transform","AFFINE","unit","synthetic-unit",
                                "slope","0.5","intercept","-10",
                                "validity",Map.of("kind","INVALID_STORED_INTERVAL","lower",-1024,"upper",-1024)));
        byte[] bytes=ascii(json(root));
        check(Arrays.equals(bytes,Files.readAllBytes(Path.of(args[0]))),"golden byte parity");
        String ms=sha(bytes);
        check(ms.equals("66a46caeeb85996557bce30103294da9bd443022c86591344a0c67aeb2ff2441"),"manifest SHA");
        var x=new BigDecimal("0.5").multiply(BigDecimal.valueOf(4));
        var y=BigDecimal.valueOf(2).multiply(BigDecimal.valueOf(3));
        check(x.multiply(x).add(y.multiply(y)).compareTo(BigDecimal.valueOf(40))==0,"length squared");
        check(new BigDecimal("0.5").multiply(BigDecimal.valueOf(2)).compareTo(BigDecimal.ONE)==0,"area");
        var expected=List.of("-16394","-10.5","-10","502","16373.5");
        int i=0;
        for(short v:values) {
            if(v==-1024) continue;
            var q=BigDecimal.valueOf(v).multiply(new BigDecimal("0.5")).subtract(BigDecimal.TEN);
            check(q.compareTo(new BigDecimal(expected.get(i++)))==0,"quantitative");
        }
        check(i==5,"validity");
        // Independent signed-code oracle: sign-extend through a shift rather than subtracting modulus.
        int[][] cases={{0x7ff,12,2047},{0x800,12,-2048},{0xfff,12,-1},{0xf800,12,-2048},{0xffff,16,-1}};
        for(int[] c:cases) check((c[0]<<(32-c[1])>>(32-c[1]))==c[2],"signed bits");
        var casesOut=new TreeMap<String,Object>();
        casesOut.put("i16-le",Map.of("manifestSha256",ms,"nativeSha256",ns,"sourceSha256",ss));
        casesOut.put("u8",unsigned(root,Path.of(args[0]).resolveSibling(
            "native-plane-synthetic.u8.golden.json"),"u8","|u1","SYNTHETIC_U8",
            new int[]{0,1,254,255,16,127},1,
            "330c11b8f1726f683b681813c1545cd646e37d58d901f4de6f11f6e62660d90c"));
        casesOut.put("u16-le",unsigned(root,Path.of(args[0]).resolveSibling(
            "native-plane-synthetic.u16-le.golden.json"),"u16-le","<u2","SYNTHETIC_U16_LE",
            new int[]{0,1,256,4095,32768,65535},2,
            "30b8cd9e58ccd96f63b7b26b7441fd5339ada115625aa7a287fc33d700984bd4"));
        System.out.println(json(Map.of("scope","INDEPENDENT_JAVA_SYNTHETIC_GOLDEN_ONLY",
            "goldenCases",casesOut,"manifestSha256",ms,"nativeSha256",ns,
            "sourceSha256",ss,"status","PASS")));
    }

    static Map<String,String> unsigned(Map<String,?> baseline,Path golden,String tag,
            String dtype,String format,int[] values,int itemsize,String expected) throws Exception {
        var source=ByteBuffer.allocate(values.length*itemsize).order(ByteOrder.LITTLE_ENDIAN);
        for(int x:values) {
            check(x>=0 && x<(1<<(8*itemsize)),"unsigned range");
            if(itemsize==1) source.put((byte)x);
            else source.putShort((short)x);
        }
        var checkSource=ByteBuffer.wrap(source.array()).order(ByteOrder.LITTLE_ENDIAN);
        for(int x:values) {
            int actual=itemsize==1?Byte.toUnsignedInt(checkSource.get()):
                Short.toUnsignedInt(checkSource.getShort());
            check(actual==x,"unsigned decode");
        }
        String header="{'descr': '"+dtype+"', 'fortran_order': False, 'shape': (2, 3, 1), }";
        int pad=64-((10+header.length()+1)%64);
        byte[] h=ascii(header+" ".repeat(pad)+"\n");
        var plane=ByteBuffer.allocate(10+h.length+source.capacity()).order(ByteOrder.LITTLE_ENDIAN);
        plane.put((byte)0x93).put(ascii("NUMPY")).put((byte)1).put((byte)0)
             .putShort((short)h.length).put(h).put(source.array());
        String ss=sha(source.array()), ns=sha(plane.array());
        var root=new TreeMap<String,Object>(baseline);
        root.put("source",Map.of("origin","LOCAL","projectId","synthetic-project","sourceId","source-"+tag,
            "sourceVersion",1,"sha256",ss,"sizeBytes",source.capacity(),"format",format));
        root.put("samples",Map.of("encoding","NPY_1_0","sha256",ns,"sizeBytes",plane.capacity(),"height",2,
            "width",3,"channels",1,"dtype",dtype,"layout","C","channelSemantics","SCALAR"));
        root.put("decoding",Map.of("decoderId","synthetic-"+tag,"decoderVersion","1",
            "policySha256",sha(ascii("synthetic-"+tag+"-v1"))));
        root.put("quantitative",Map.of("state","VERIFIED","transform","IDENTITY","unit","synthetic-unit",
            "validity",Map.of("kind","ALL_VALID")));
        byte[] bytes=ascii(json(root));
        check(Arrays.equals(bytes,Files.readAllBytes(golden)),"unsigned golden byte parity");
        String ms=sha(bytes);
        check(ms.equals(expected),"unsigned golden digest");
        return Map.of("manifestSha256",ms,"nativeSha256",ns,"sourceSha256",ss);
    }
}
