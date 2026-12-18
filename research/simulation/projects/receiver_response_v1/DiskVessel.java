import com.comsol.model.Model;
import com.comsol.model.util.ModelUtil;
public class DiskVessel {
 static void solve(String name,double resistance,double speed,double rot,String grid)throws Exception{
  Model m=ModelUtil.load("IccpInput",PairedAir.ROOT+"01_vessel_background/iccp_v1/models/submarine_iccp_base_10A.mph");
  var c=m.component("c");var v=c.variable("v");var ge=c.physics("ge").feature("ge1");
  m.param().set("Rshaft",resistance+"[ohm]");
  ge.set("name",new String[]{"Vm","Vprop"});
  ge.set("equation",new String[]{"iwetSteel(jsteel)+iwetProp(jprop)+I_total","(Vprop-Vm+Rshaft*iwetProp(jprop))/1[ohm]"});
  ge.set("initialValueU",new String[]{"-0.518","-0.514"});
  v.set("jprop","prop_damage*nab(Vprop-V)");
  m.param().set("Bvert","-40[uT]");
  m.func().create("disk","Interpolation");var f=m.func("disk");
  f.set("source","file");f.set("filename",PairedAir.ROOT+"simulation/projects/receiver_response_v1/velocity.txt");
  f.set("nargs","2");f.set("funcs",new String[][]{{"dax","1"},{"drad","2"},{"dtan","3"}});f.importData();
  v.set("sd","-(x+26.1[m])/1[m]");v.set("rd","sqrt(y^2+(z+depth_sub)^2+1e-14[m^2])/1[m]");
  v.set("maskd",speed+"[m/s]*flc2hs(59-sd,4)*flc2hs(sd+7,1)*flc2hs(9-rd,0.8)");
  v.set("Uxw","-maskd*dax(sd,rd)");
  v.set("Uyw","maskd*(drad(sd,rd)*y-"+rot+"*dtan(sd,rd)*(z+depth_sub))/(rd*1[m])");
  v.set("Uzw","maskd*(drad(sd,rd)*(z+depth_sub)+"+rot+"*dtan(sd,rd)*y)/(rd*1[m])");
  c.physics("ec").create("motion","ExternalCurrentDensity",3);
  c.physics("ec").feature("motion").selection().named("g_sea_dom");
  c.physics("ec").feature("motion").set("Je",new String[]{"sigma_w*Uyw*Bvert","-sigma_w*Uxw*Bvert","0"});
  var mesh=c.mesh("mesh");
  mesh.feature("radial").set("sizeexpr","min(2[m]+0.10*sqrt(x^2+y^2+(z+depth_sub)^2),"+grid+"[m]+0.24*max(0[m],sqrt(max(0[m],abs(x+56[m])-31[m])^2+y^2+(z+depth_sub)^2)-1.5[m]))");
  mesh.feature("radial").set("cellsize","2.5[m]");
  mesh.feature("propsize").set("hmax","0.23[m]");
  m.sol("sol1").runAll();
  System.out.println("MESH,"+name+","+mesh.getVertex()[0].length+","+java.util.Arrays.deepHashCode(mesh.getVertex())+","+java.util.Arrays.deepHashCode(mesh.getElem("tet")));
  var a=m.result().numerical().create("circuit","EvalGlobal");
  a.set("data","dset1");a.set("expr",new String[]{"Vm","Vprop","iwetSteel(jsteel)","iwetProp(jprop)","iwetSteel(jsteel)+iwetProp(jprop)+I_total","Vprop-Vm+Rshaft*iwetProp(jprop)"});
  System.out.print("AUDIT,"+name);for(double[] row:a.getReal())System.out.print(","+row[0]);System.out.println();
  m.description("Oseen actuator disk velocity, 10 A, Rshaft 1 mohm");
  PairedAir.solveAir(m,"paired_"+name,"base",.8);
 }
 public static void main(String[] args)throws Exception{
  solve("d0",.001,0,0,"0.42");
  solve("d1",.001,1,1,"0.42");
  solve("d2",.001,1,0,"0.42");
  solve("f0",.001,0,0,"0.26");
  solve("f1",.001,1,1,"0.26");
 }
}
