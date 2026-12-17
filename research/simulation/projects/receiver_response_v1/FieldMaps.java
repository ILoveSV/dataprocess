import com.comsol.model.Model;
import com.comsol.model.util.ModelUtil;
public class FieldMaps {
 static final String dir=PairedAir.ROOT+"simulation/projects/receiver_response_v1/iccp_air_paired_";
 static void sample(Model m,String id,boolean air){
 var n=m.result().numerical().create(air?"sampleA":"sampleW","Interp");
 n.set("data",air?m.result().dataset("airRX").getString("data"):"dset1");
 n.set("expr",air?new String[]{"a.Va","-a.Vax","-a.Vay","-a.Vaz"}:new String[]{"c.V","-c.Vx","-c.Vy","-c.Vz","c.Uxw","c.Uyw","c.Uzw"});
 double[][] p=new double[3][161*101];
 for(int i=0;i<p[0].length;i++){p[0][i]=-100+i%161;p[1][i]=air?i/161-50:0;p[2][i]=air?1:-50+.5*(i/161);}
 n.setInterpolationCoordinates(p);var u=n.getData();
 StringBuilder b=new StringBuilder();
 for(int i=0;i<p[0].length;i++){b.append(air?"AIR,":"WET,").append(id).append(",").append(i);for(var a:u)b.append(",").append(a[0][i]);b.append("\n");}
 System.out.print(b.toString());
 }
 public static void main(String[] args)throws Exception{
 for(String id:new String[]{"ref","low","high","midlow","midhigh","swirl","0","10","5","20"}){
 boolean change=Character.isDigit(id.charAt(0));
 Model m=ModelUtil.load("m",dir+(change?"ref":id)+"_base.mph");
 if(change){
 m.param().set("I_total",id+"[A]");
 m.study("std").feature("stat").setSolveFor("/physics/esAir",false);m.sol("sol1").runAll();m.sol("sol2").runAll();
 m.description("Detailed hull, ICCP "+id+" A, shaft 1 milliohm");
 m.save(dir+id+"_base.mph");
 }
 var mesh=m.component("c").mesh("mesh");
 System.out.println("HASH,"+id+","+java.util.Arrays.deepHashCode(mesh.getVertex())+","+java.util.Arrays.deepHashCode(mesh.getElem("tet"))+","+java.util.Arrays.deepHashCode(m.component("a").mesh("ma").getVertex()));
 System.out.print("CHECK,"+id);for(double[] row:m.result().numerical("circuit").getReal())System.out.print(","+row[0]);System.out.println();sample(m,id,true);sample(m,id,false);ModelUtil.remove("m");
 }
 }
}
