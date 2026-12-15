import java.nio.file.*;
import java.util.*;
public class Mlh915Golden {
    static void eq(Object a,Object b) { if(!Objects.equals(a,b)) throw new AssertionError(a+" != "+b); }
    static long pow10(int n) { long v=1; while(n-->0)v*=10; return v; }
    public static void main(String[] args) throws Exception {
        var widths=Map.of("H9_333_V1",new int[]{3,3,3},"H9_2223_V1",new int[]{2,2,2,3},
            "H12_3333_V1",new int[]{3,3,3,3},"H15_33333_V1",new int[]{3,3,3,3,3});
        var lines=Files.readAllLines(Path.of("docs/contracts/examples/mlh915-code-v1.psv"));eq(lines.size(),12);
        for(var line:lines.subList(1,lines.size())){
            var r=line.split("\\|",-1);var w=widths.get(r[0]);int length=Arrays.stream(w).sum();
            long n=Long.parseLong(r[1]),rest=n;String[] segments=new String[w.length];
            for(int i=w.length-1;i>=0;i--){long divisor=pow10(w[i]);segments[i]=String.format(Locale.ROOT,"%0"+w[i]+"d",rest%divisor);rest/=divisor;}
            var path=new ArrayList<String>();int remaining=length;
            for(int i=0;i<w.length;i++){remaining-=w[i];if(Long.parseLong(segments[i])==0)break;
                long power=pow10(remaining);path.add(String.format(Locale.ROOT,"%0"+length+"d",n/power*power));}
            eq(String.join(",",segments),r[2]);eq(path.size(),Integer.parseInt(r[3]));
            eq(path.size()>1?path.get(path.size()-2):"-",r[4]);eq(n,Long.parseLong(r[5]));eq(String.join(",",path),r[6]);
            eq(String.format(Locale.ROOT,"%0"+length+"d",n),r[1]);
            if(length==9)eq((long)Math.toIntExact(n),n);
        }
        eq((float)999999998,(float)999999999);
        System.out.println("mlH915 Java oracle: 11/11 golden vectors; float32 collision confirmed");
    }
}
