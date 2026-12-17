import com.comsol.model.Model;
import com.comsol.model.util.ModelUtil;
public class PipeMotion {
 public static void main(String[] args)throws Exception{
 for(int f:new int[]{50,30}){
 Model m=ModelUtil.load("Pipe",f==50?Pump180.root+"models/water_loop_streaming_potential_v7_solved.mph":Pump180.out+"pipe30.mph");
 var c=m.component("comp1");var ec=c.physics("ec");
 String tag=m.result().dataset("dset1").getString("solution");
 System.out.println("SOLUTION,"+tag);
 ec.feature("streamCurrent").set("Je",new String[]{"-sigma_water*40[uT]*withsol('"+tag+"',v)","sigma_water*40[uT]*withsol('"+tag+"',u)","0"});
 m.study().create("motion");m.study("motion").create("stat","Stationary");
 m.study("motion").feature("stat").setSolveFor("/physics/spf",false);
 m.study("motion").run();
 String ds="";
 for(String s:m.result().dataset().tags())if(m.result().dataset(s).getType().equals("Solution")&&!m.result().dataset(s).getString("solution").equals(tag))ds=s;
 System.out.println("DATASET,"+ds);
 double[][] p=new double[3][211*71];
 for(int i=0;i<p[0].length;i++){p[0][i]=.00001+2.79998*(i%211)/210;p[1][i]=-.01995+.0399*(i/211)/70;}
 Pump180.dump(m,"mot"+f,ds,new String[]{"V","ec.Ey","ec.normE"},p);
 m.save(Pump180.out+"motion"+f+".mph");ModelUtil.remove("Pipe");
 }
 }
}
