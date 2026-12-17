import com.comsol.model.Model;
import com.comsol.model.util.ModelUtil;
public class Pump180 {
 static final String root="C:/Users/17584/Documents/ALearning/Project/tools/DataProcess/research/simulation/";
 static final String out=root+"projects/water_circulation/";
 static void dump(Model m,String name,String ds,String[] expr,double[][] pts){
 var n=m.result().numerical().create("samples","Interp");n.set("data",ds);n.set("expr",expr);n.setInterpolationCoordinates(pts);
 var u=n.getData();StringBuilder b=new StringBuilder();
 for(int i=0;i<pts[0].length;i++){b.append("SAMPLE,").append(name).append(",").append(i);for(var a:u)b.append(",").append(a[a.length-1][i]);b.append("\n");}
 System.out.print(b.toString());m.result().numerical().remove("samples");
 }
 static void group(int r,boolean fine)throws Exception{
 Model m=ModelUtil.load("M",root+"models/water_system_3d_minimal_electric_v13.mph");
 m.param().set("water_volume","180[L]");m.param().set("air_radius",r+"[m]");
 var c=m.component("comp2");var ec=c.physics("ec");
 c.geom("geom2").feature("waterEq").label("180 L water");c.geom("geom2").run();
 if(fine){var mesh=c.mesh("mesh2");mesh.create("refineW","Size");var sz=mesh.feature("refineW");sz.selection().named("geom2_waterEq_dom");sz.set("custom",true);sz.set("hmaxactive",true);sz.set("hmax","0.028[m]");mesh.feature().move("refineW",1);}
 var ma=c.mesh("mesh2");ma.create("along","SizeExpression");var se=ma.feature("along");se.set("sizeexpr",(fine?"0.048":"0.075")+"[m]+0.38*sqrt(x^2+(z-0.5[m])^2+max(0[m],abs(y+2.78[m])-2.1[m])^2)");se.set("gridtype","cellsize");se.set("cellsize","0.12[m]");ma.feature().move("along",1);
 double h=.18/Math.PI/.275/.275;
 // Closed recirculation in vertical x,z planes inside the tank.
 m.param().set("Hw",h+"[m]");m.param().set("Rw","0.275[m]");m.param().set("Qw","6.3[m^3/h]");
 c.variable().create("roll");var v=c.variable("roll");
 v.set("Zr","(z-0.005[m])/Hw");v.set("Fr","1-(x^2+y^2)/Rw^2");
 v.set("Ur","15*Qw/(16*Rw*Hw)");
 v.set("UxR","-pi*Ur*Fr^2*sin(2*pi*Zr)");v.set("UzR","-4*Ur*Hw*x/Rw^2*Fr*sin(pi*Zr)^2");
 ec.create("rollJ","ExternalCurrentDensity",3);ec.feature("rollJ").selection().named("geom2_waterEq_dom");
 ec.feature("rollJ").set("Je",new String[]{"0","sigma_water*UxR*40[uT]*rollOn","0"});
 for(int f:new int[]{1,30,50,4000,8000,12000}){
 String id=r+(fine?"F":"B")+f;
 m.description("180 L: prescribed circulation at 1 mHz or isolated cable source");m.param().set("rollOn",f==1?"1":"0");
 String[] phase={"1","exp(-i*2*pi/3)","exp(i*2*pi/3)"};
 for(int k=0;k<3;k++)ec.feature("potMotor"+(k+1)).set("V0",f==1?"0[V]":f>50?"1[V]":(f==30?"0.6":"1")+"*V_phase*"+phase[k]);
 m.study("stdField").feature("freq").set("plist",f==1?"0.001":""+f);
 m.study("stdField").run();
 System.out.println("DONE,"+id+","+m.param().evaluate("V_phase")+","+c.mesh("mesh2").getVertex()[0].length);
 int n=81+(r==10&&!fine?121*101:0);
 double[][] p=new double[3][n];
 for(int i=0;i<n;i++){int j=i-81;p[0][i]=i<81?0:-1.5+.035*(j%121);p[1][i]=i<81?-.78-.05*i:-4.5+.055*(j/121);p[2][i]=.5;}
 dump(m,id,"dset1",new String[]{"abs(V)","abs(ec.Ex)","abs(ec.Ey)","abs(ec.Ez)","real(V)","real(ec.Ey)"},p);
 if(r==10&&!fine){
 if(f==1){
 double[][] q=new double[3][101*121];
 for(int i=0;i<q[0].length;i++){q[0][i]=-.27+.0054*(i%101);q[1][i]=.025;q[2][i]=.007+(h-.004)*(i/101)/120;}
 dump(m,"roll","dset1",new String[]{"UxR","UzR","real(V)","abs(ec.Ey)"},q);}
 m.save(out+"pump180_"+f+".mph");}
 }
 ModelUtil.remove("M");
 }
 public static void main(String[] args)throws Exception{group(10,false);group(10,true);group(8,false);}
}
