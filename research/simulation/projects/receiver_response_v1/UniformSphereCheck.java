import com.comsol.model.Model;
import com.comsol.model.util.ModelUtil;

public class UniformSphereCheck {
  public static void main(String[] args) throws Exception {
    Model m=ModelUtil.create("SphereCheck");
    m.param().set("a","1[mm]"); m.param().set("R","10[mm]");
    m.param().set("E0","1[V/m]"); m.param().set("hs","0.35[mm]");
    m.component().create("c",true);
    var c=m.component("c"); var g=c.geom().create("g",3);
    g.lengthUnit("m");
    for(String[] s:new String[][]{{"outer","R"},{"inner","a"}}) {
      g.create(s[0],"Sphere");g.feature(s[0]).set("r",s[1]);
      g.feature(s[0]).set("selresult",true);
      g.feature(s[0]).set("selresultshow","all");
    }
    g.create("shell","Difference");g.feature("shell").selection("input").set("outer");
    g.feature("shell").selection("input2").set("inner");g.feature("shell").set("keepsubtract",true);
    g.feature("shell").set("selresult",true);
    g.feature("shell").set("selresultshow","all");g.run();
    c.material().create("airMat","Common");c.material("airMat").selection().named("g_shell_dom");
    c.material("airMat").propertyGroup("def").set("relpermittivity","1");
    c.physics().create("es","Electrostatics","g");
    c.physics("es").selection().named("g_shell_dom");
    c.physics("es").create("sphereZero","Ground",2);
    c.physics("es").feature("sphereZero").selection().named("g_inner_bnd");
    c.selection().create("outerSelect","Difference");c.selection("outerSelect").set("entitydim",2);
    c.selection("outerSelect").set("add",new String[]{"g_shell_bnd"});
    c.selection("outerSelect").set("subtract",new String[]{"g_inner_bnd"});
    c.physics("es").create("excitation","ElectricPotential",2);
    c.physics("es").feature("excitation").selection().named("outerSelect");
    c.physics("es").feature("excitation").set("V0","-E0*z*(1-(a/R)^3)");
    c.cpl().create("sphereInt","Integration");
    c.cpl("sphereInt").selection().named("g_inner_bnd");c.cpl("sphereInt").set("intorder",8);
    c.variable().create("diag");
    c.variable("diag").set("charge","epsilon0_const*(es.Ex*x+es.Ey*y+es.Ez*z)/a");
    c.mesh().create("mesh","g");
    c.mesh("mesh").feature("size").set("custom",true);
    c.mesh("mesh").feature("size").set("hmax","2[mm]");
    c.mesh("mesh").feature("size").set("hmin","0.06[mm]");
    c.mesh("mesh").create("sphereSize","Size");
    c.mesh("mesh").feature("sphereSize").selection().geom("g",2);
    c.mesh("mesh").feature("sphereSize").selection().named("g_inner_bnd");
    c.mesh("mesh").feature("sphereSize").set("custom",true);
    c.mesh("mesh").feature("sphereSize").set("hmaxactive",true);
    c.mesh("mesh").feature("sphereSize").set("hmax","hs");
    c.mesh("mesh").create("tet","FreeTet");
    c.mesh("mesh").feature("tet").selection().named("g_shell_dom");
    m.study().create("std");m.study("std").create("stat","Stationary");
    m.result().numerical().create("audit","EvalGlobal");
    m.result().numerical("audit").set("expr",new String[]{
        "sphereInt(if(z>0,charge,-charge))","sphereInt(charge)","6*pi*epsilon0_const*a^2*E0"});
    for(String size:new String[]{"0.35[mm]","0.18[mm]"}) {
      m.param().set("hs",size);c.mesh("mesh").run();m.study("std").run();
      m.result().numerical("audit").set("data","dset1");
      double[][] a=m.result().numerical("audit").getReal();
      System.out.println("SPHERE,"+size+","+a[0][0]+","+a[1][0]+","+a[2][0]);
    }
    m.save(ReceiverFields.OUT+"uniform_sphere_check.mph");
    ModelUtil.remove("SphereCheck");
  }
}
