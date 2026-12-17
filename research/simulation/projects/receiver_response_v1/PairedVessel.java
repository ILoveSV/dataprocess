import com.comsol.model.Model;
import com.comsol.model.util.ModelUtil;
public class PairedVessel {
 static void solve(String name,double resistance,double speed,double rot,String grid)throws Exception{
  Model m=ModelUtil.load("IccpInput",PairedAir.ROOT+"01_vessel_background/iccp_v1/models/submarine_iccp_base_10A.mph");
  var c=m.component("c");var v=c.variable("v");var ge=c.physics("ge").feature("ge1");
  m.param().set("Rshaft",resistance+"[ohm]");
  ge.set("name",new String[]{"Vm","Vprop"});
  ge.set("equation",new String[]{"iwetSteel(jsteel)+iwetProp(jprop)+I_total","(Vprop-Vm+Rshaft*iwetProp(jprop))/1[ohm]"});
  ge.set("initialValueU",new String[]{"-0.518","-0.514"});
  v.set("jprop","prop_damage*nab(Vprop-V)");
  m.param().set("Uref",speed+"[m/s]");
  m.param().set("Urot",rot+"[m/s]");
  m.param().set("Bvert","-40[uT]");
  m.param().set("Lw","20[m]");m.param().set("Rw","8[m]");
  v.set("Xw","(x+48[m])/Lw");v.set("rw2","(y^2+(z+depth_sub)^2)/Rw^2");
  v.set("Fw","max(0,1-Xw^2-rw2)");
  v.set("Wrot","Urot*sqrt(7)*(7/6)^3*Fw^3/Rw");
  v.set("Uxw","-Uref*Fw^3*(Fw-4*rw2)");
  v.set("Uyw","-4*Uref*Fw^3*y*Xw/Lw-Wrot*(z+depth_sub)");
  v.set("Uzw","-4*Uref*Fw^3*(z+depth_sub)*Xw/Lw+Wrot*y");
  c.physics("ec").create("motion","ExternalCurrentDensity",3);
  c.physics("ec").feature("motion").selection().named("g_sea_dom");
  c.physics("ec").feature("motion").set("Je",new String[]{"sigma_w*Uyw*Bvert","-sigma_w*Uxw*Bvert","0"});
  var mesh=c.mesh("mesh");
  if(grid.equals("local")){
   mesh.feature("radial").set("sizeexpr","min(2[m]+0.10*sqrt(x^2+y^2+(z+depth_sub)^2),0.85[m]+0.32*max(0[m],sqrt(((x+48[m])/2.5)^2+y^2+(z+depth_sub)^2)-9[m]))");
   mesh.feature("radial").set("cellsize","2[m]");
   mesh.feature("propsize").set("hmax","0.23[m]");
  }
  m.sol("sol1").runAll();
  System.out.println("MESH,"+name+","+mesh.getVertex()[0].length+","+java.util.Arrays.deepHashCode(mesh.getVertex())+","+java.util.Arrays.deepHashCode(mesh.getElem("tet")));
  var a=m.result().numerical().create("circuit","EvalGlobal");
  a.set("data","dset1");a.set("expr",new String[]{"Vm","Vprop","iwetSteel(jsteel)","iwetProp(jprop)","iwetSteel(jsteel)+iwetProp(jprop)+I_total","Vprop-Vm+Rshaft*iwetProp(jprop)"});
  System.out.print("AUDIT,"+name);for(double[] row:a.getReal())System.out.print(","+row[0]);System.out.println();
  m.description("Fixed ICCP 10 A; lumped shaft resistance and prescribed divergence-free wake; stationary.");
  PairedAir.solveAir(m,"paired_"+name,grid,.8);
 }
 public static void main(String[] args)throws Exception{
  solve("ref",.001,0,0,"base");
  solve("low",.0005,0,0,"base");
  solve("high",.0015,0,0,"base");
  solve("midlow",.001-.0005/Math.sqrt(2),0,0,"base");
  solve("midhigh",.001+.0005/Math.sqrt(2),0,0,"base");
  solve("flow",.001,1,0,"base");
  solve("swirl",.001,1,1,"base");
  solve("swirlHalf",.001,.5,.5,"base");
  solve("swirlRev",.001,-1,-1,"base");
  solve("refFine",.001,0,0,"local");
  solve("swirlFine",.001,1,1,"local");
  solve("flowFine",.001,1,0,"local");
  solve("lowFine",.0005,0,0,"local");
  solve("highFine",.0015,0,0,"local");
 }
}
