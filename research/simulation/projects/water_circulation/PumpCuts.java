import com.comsol.model.Model;
import com.comsol.model.util.ModelUtil;
public class PumpCuts {
 public static void main(String[] args)throws Exception{
 for(int f:new int[]{50,8000,1}){
 Model m=ModelUtil.load("S",Pump180.out+"pump180_"+f+".mph");
 double[][] p=new double[3][151*151];
 for(int i=0;i<p[0].length;i++){
 p[0][i]=f==1?0:1.74;
 p[1][i]=f==1?-.273+.546*(i%151)/150:-.03+.06*(i%151)/150;
 p[2][i]=f==1?.006+.755*(i/151)/150:.37+.06*(i/151)/150;}
 Pump180.dump(m,"section"+f,"dset1",new String[]{"real(V)","abs(V)","abs(ec.Ex)","abs(ec.Ey)","abs(ec.Ez)"},p);
 System.out.println("PARAM,"+m.param().evaluate("water_volume")+","+m.param().evaluate("sigma_water"));
 ModelUtil.remove("S");
 }
 }
}
