#!/bin/bash

module add python

#Subsitute the space between MPI and Put/Get (eazy to manage in the lucia_output.py script)
for i in lucia.0*; do
		sed -i 's/MPI /MPI_/g' $i
done

#Append all the files corresponding to the same model to outfile
end="$(ls -1q lucia.*.000000 | wc -l)"
for ((i=1; i<=end; i++)); do
	outfile=lucia.0$i.out
	for file in lucia.0$i.0*; do
			echo $file
			cat $file >> $outfile
	done
	echo "Resulting file: $outfile"
	#run the python script
	python ./lucia_output.py $outfile 
done
exit 0

#This will create a csv file for each component (excluding IO servers) involved in the coupling
#with a lot of information. Just check it out!
