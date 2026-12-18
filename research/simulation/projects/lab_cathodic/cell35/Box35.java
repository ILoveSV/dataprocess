import com.comsol.model.*;
import com.comsol.model.util.ModelUtil;
public class Box35 {
static String path="C:/Users/17584/Documents/ALearning/Project/tools/DataProcess/research/simulation/projects/lab_cathodic/cell35/";
static void sample(Model m,String id,String view,int nx,int ny,double x,double dx,double y,double dy,double z,double dz){
var a=m.result().numerical().create("s35","Interp");a.set("data","dset1");a.set("expr",new String[]{"real(V)","real(ec.Ex)","real(ec.Ey)","real(ec.Ez)"});
double[][] p=new double[3][nx*ny];
for(int i=0;i<nx*ny;i++){p[0][i]=x+dx*(i%nx);p[1][i]=y+dy*(i/nx);p[2][i]=z+dz*(i/nx);}
a.setInterpolationCoordinates(p);var u=a.getData();StringBuilder b=new StringBuilder();
for(int i=0;i<nx*ny;i++){b.append(view+","+id);for(double[] v:p)b.append(","+v[i]);for(var v:u)b.append(","+v[0][i]);b.append("\n");}
System.out.print(b.toString());m.result().numerical().remove("s35");}
public static void main(String[] args)throws Exception{
for(String k:new String[]{"base","wide","fine"}){
Model m=ModelUtil.load("box",path+"../rectangular_tank_v2/rectangular_tank_20V_external_v2.mph");
var c=m.component("c");m.param().set("sigma_water","0.005[S/m]","Equivalent conductivity");
m.param().set("V_diff","1[V]");
if(k.equals("wide")){m.param().set("air_r","15[m]");m.param().set("air_h","15[m]");c.geom("g").run();}
if(k.equals("fine")){m.param().set("h_water","7[mm]");m.param().set("h_near","0.045[m]");m.param().set("h_mid","0.15[m]");}
c.mesh("mesh").run();
String flux="0";
for(String f:new String[]{"floor","ceiling","left","right","front","back"}){
c.cpl().create("q"+f,"Integration");c.cpl("q"+f).selection().named(f);flux+="+q"+f+"(nx*ec.Dx+ny*ec.Dy+nz*ec.Dz)";}
for(int i=0;i<(k.equals("base")?2:1);i++){
String id=k+i;m.param().set("V_cm",i+"[V]");m.sol("sol1").runAll();
var a=m.result().numerical().create("calc35"+i,"EvalGlobal");a.set("data","dset1");a.set("expr",new String[]{"waterInt(sigma_water*ec.normE^2)/V_diff",flux});
System.out.println("STAT,"+id+","+a.getReal()[0][0]+","+a.getReal()[1][0]);
sample(m,id,"LINE",71,5,.604,.05,0,0,.246,.25);
if(i==0)sample(m,id,"WET",201,101,-.099,.00099,0,0,.001,.00102);
if(k.equals("base")){
sample(m,id,"AIR",161,81,-1.5,.025,0,0,.116,.02);
sample(m,id,"PLAN",161,101,-1.5,.025,-1.25,.025,.496,0);
sample(m,id,"GAP",101,101,-.006,.00048,-.099,.00198,.0545,0);
}
}
ModelUtil.remove("box");}
}}